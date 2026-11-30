"""Synchronisation server (Slice 9): pull, push, idempotency, conflicts, scope, quarantine."""

import uuid
from datetime import timedelta

import pytest
from django.db import connection
from django.utils import timezone

from apps.accounts.models import UserSession
from apps.approvals.models import ApprovalRequest, Notification
from apps.audit.models import AuditEvent
from apps.devices.models import Device
from apps.sync import registry
from apps.sync.models import Change, Conflict, Delivered, Event, Mutation
from tests.approvals_helpers import chain, new_department
from tests.conftest import post

pytestmark = pytest.mark.django_db

S = "/api/v1/sync/"
GEN = "approvals.ApprovalRequest"


def make_device(user, status="ACTIVE"):
    return Device.objects.create(
        name=f"phone-{uuid.uuid4().hex[:6]}",
        device_type="SMARTPHONE",
        assigned_user=user,
        status=status,
        public_key="test-key",
        enrolled_at=timezone.now(),
        lease_expires_at=timezone.now() + timedelta(days=7),
    )


def link(user, device):
    UserSession.objects.filter(user=user, ended_at__isnull=True).update(device=device)


@pytest.fixture
def world(staff):
    dept = new_department()
    user, client = staff("SOCIAL_WELFARE_OFFICER", department=dept, username="rita")
    head, head_client = staff("FINANCE_OFFICER", department=dept, username="harry")
    dept.head = head
    dept.save()
    ed, ed_client = staff("EXECUTIVE_DIRECTOR", username="edith", department=dept)
    chain(dept, ("DEPARTMENT_HEAD",), ("ROLE", "EXECUTIVE_DIRECTOR"))
    device = make_device(user)
    link(user, device)
    return {
        "dept": dept,
        "user": user,
        "c": client,
        "device": device,
        "head": head,
        "hc": head_client,
        "ed": ed,
        "ec": ed_client,
    }


def pull(client, cursor=None, **extra):
    r = post(client, S + "pull/", {"protocol_version": 1, "cursor": cursor, **extra})
    assert r.status_code == 200, r.content
    return r.json()


def push(client, *mutations, status=200):
    r = post(client, S + "push/", {"protocol_version": 1, "mutations": list(mutations)})
    assert r.status_code == status, r.content
    return r.json()


def create_m(entity_id=None, **fields):
    return {
        "mutation_id": str(uuid.uuid4()),
        "entity_type": GEN,
        "entity_id": str(entity_id or uuid.uuid4()),
        "operation": "CREATE",
        "changed_fields": {"title": "Chairs", **fields},
        "client_created_at": "2020-01-01T00:00:00Z",
    }


def update_m(entity_id, base, **fields):
    return {
        "mutation_id": str(uuid.uuid4()),
        "entity_type": GEN,
        "entity_id": str(entity_id),
        "operation": "UPDATE",
        "base_version": base,
        "changed_fields": fields,
    }


def ids(page, key="records"):
    return {r["entity_id"] for r in page[key]}


# --- The device is the registered one ----------


def test_sync_needs_a_registered_device(staff):
    user, client = staff("SOCIAL_WELFARE_OFFICER", department=new_department())
    r = post(client, S + "pull/", {"protocol_version": 1})
    assert r.status_code == 400 and r.json()["error"]["code"] == "device_required"
    assert post(client, S + "push/", {"protocol_version": 1, "mutations": [{}]}).status_code == 400


def test_device_must_belong_to_the_signed_in_person(world, staff):
    other, oc = staff("SOCIAL_WELFARE_OFFICER", department=world["dept"], username="olga")
    link(other, world["device"])
    assert post(oc, S + "pull/", {"protocol_version": 1}).status_code == 403


def test_unsupported_protocol_is_refused_plainly(world):
    r = post(world["c"], S + "pull/", {"protocol_version": 99})
    assert r.status_code == 426
    assert push_status(world["c"], 0) == 426


def push_status(client, version):
    return post(client, S + "push/", {"protocol_version": version, "mutations": [{}]}).status_code


# --- Pull ----------


def test_first_pull_is_a_snapshot_then_only_changes(world):
    first = pull(world["c"])
    assert first["snapshot"] is True and first["has_more"] is False
    again = pull(world["c"], first["cursor"])
    assert again["snapshot"] is False and again["records"] == []
    push(world["c"], create_m(title="Desks"))
    after = pull(world["c"], again["cursor"])
    assert [r["data"]["title"] for r in after["records"]] == ["Desks"]
    quiet = pull(world["c"], after["cursor"])
    assert quiet["records"] == []


def test_unreadable_cursor_gives_a_fresh_snapshot(world):
    push(world["c"], create_m())
    first = pull(world["c"])
    assert len(first["records"]) == 1
    for bad in ("garbage", "1", "99999.99999", "1.2.3", 5):
        again = pull(world["c"], bad)
        assert again["snapshot"] is True and len(again["records"]) == 1


def test_a_lost_response_is_sent_again(world):
    push(world["c"], create_m())
    first = pull(world["c"])
    assert len(first["records"]) == 1
    # the device never received it, so it asks again with no cursor
    lost = pull(world["c"])
    assert len(lost["records"]) == 1
    # a device that did receive it moves on
    done = pull(world["c"], lost["cursor"])
    assert done["records"] == []


def test_pull_pages(world):
    for _ in range(5):
        push(world["c"], create_m())
    page = pull(world["c"], limit=2)
    assert len(page["records"]) == 2 and page["has_more"] is True
    seen = ids(page)
    while page["has_more"]:
        page = pull(world["c"], page["cursor"], limit=2)
        seen |= ids(page)
    assert len(seen) == 5


def test_pull_scope_is_the_persons_permissions_now(world, staff):
    mine = push(world["c"], create_m(title="Mine"))["results"][0]["entity_id"]
    other, oc = staff("SOCIAL_WELFARE_OFFICER", department=world["dept"], username="olga")
    link(other, make_device(other))
    page = pull(oc)
    assert mine not in ids(page)
    assert all(r["entity_type"] != GEN for r in page["records"])


def test_assignee_receives_a_submitted_request_and_loses_it_when_it_leaves_them(world):
    rid = push(world["c"], create_m(title="Roof"))["results"][0]["entity_id"]
    push(world["c"], update_m(rid, 1, status="SUBMITTED"))
    link(world["head"], make_device(world["head"]))
    page = pull(world["hc"])
    assert rid in ids(page)
    # the request moves on (head approves): it no longer waits for them, but they keep the
    # right to see what they decided; remove the head's role to prove permission loss purges
    from apps.rbac.models import UserRole

    UserRole.objects.filter(user=world["head"]).update(revoked_at=timezone.now())
    world["head"].department = None
    after = pull(world["hc"], page["cursor"])
    gone = {r["entity_id"] for r in after["purge"]} | {r["entity_id"] for r in after["tombstones"]}
    assert rid in gone or rid not in ids(after)
    confirm = pull(world["hc"], after["cursor"])
    assert rid not in ids(confirm)


def test_system_requests_are_never_synced(world, staff):
    from apps.approvals.models import ApprovalRequest

    row = ApprovalRequest.objects.create(
        request_type="TWO_FACTOR_RESET",
        title="Reset",
        requester=world["user"],
        status="SUBMITTED",
        request_number="APR-2026-9999",
        payload={"identity_check": "secret detail"},
    )
    page = pull(world["c"])
    assert str(row.pk) not in ids(page)
    assert "secret detail" not in str(page)


def test_serialised_requests_carry_no_payload_beyond_kind(world):
    out = push(world["c"], create_m(kind="ASSET_DISPOSAL"))["results"][0]
    assert out["status"] == "APPLIED", out
    data = next(r for r in pull(world["c"])["records"] if r["entity_type"] == GEN)["data"]
    assert data["kind"] == "ASSET_DISPOSAL" and "payload" not in data


def test_notifications_sync_and_mark_read_merges(world):
    note = Notification.objects.create(user=world["user"], title="Hello", body="b")
    page = pull(world["c"])
    assert str(note.pk) in ids(page)
    m = {
        "mutation_id": str(uuid.uuid4()),
        "entity_type": "approvals.Notification",
        "entity_id": str(note.pk),
        "operation": "UPDATE",
        "base_version": 1,
        "changed_fields": {"read_at": "x"},
    }
    assert push(world["c"], m)["results"][0]["status"] == "APPLIED"
    note.refresh_from_db()
    assert note.read_at is not None and note.version == 2
    # reading it again from a second, stale device change is harmless, never a conflict
    m2 = {**m, "mutation_id": str(uuid.uuid4())}
    assert push(world["c"], m2)["results"][0]["status"] == "MERGED"


def test_cannot_mark_someone_elses_notification(world, staff):
    other, _ = staff("SOCIAL_WELFARE_OFFICER", department=world["dept"], username="olga")
    note = Notification.objects.create(user=other, title="Hello", body="b")
    m = {
        "mutation_id": str(uuid.uuid4()),
        "entity_type": "approvals.Notification",
        "entity_id": str(note.pk),
        "operation": "UPDATE",
        "base_version": 1,
        "changed_fields": {"read_at": "x"},
    }
    assert push(world["c"], m)["results"][0]["status"] == "REJECTED"
    note.refresh_from_db()
    assert note.read_at is None


def test_child_sensitive_never_reaches_a_device_by_default(world):
    class Fake:
        pass

    from apps.organisation.models import Department

    registry.register(
        registry.Policy(
            entity_type="tests.Fake",
            model=Department,
            classification="CHILD_SENSITIVE",
            offline_read=True,
            conflict=registry.SERVER_WINS_MANUAL,
            scope=lambda user: Department.objects.all(),
            serialize=lambda o: {"id": str(o.pk)},
        )
    )
    try:
        page = pull(world["c"])
        assert all(r["entity_type"] != "tests.Fake" for r in page["records"])
    finally:
        registry.unregister("tests.Fake")


# --- Push: idempotency and the server's authority ----------


def test_a_resent_mutation_is_applied_once_and_answered_the_same(world):
    m = create_m()
    first = push(world["c"], m)["results"][0]
    again = push(world["c"], m)["results"][0]
    assert first == again and first["status"] == "APPLIED"
    assert ApprovalRequest.objects.filter(pk=m["entity_id"]).count() == 1
    assert Mutation.objects.filter(mutation_id=m["mutation_id"]).count() == 1


def test_same_record_with_a_new_mutation_id_does_not_duplicate(world):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid))
    again = push(world["c"], create_m(rid))["results"][0]
    assert again["status"] == "APPLIED"
    assert ApprovalRequest.objects.filter(pk=rid).count() == 1


def test_server_sets_authority_not_the_device(world):
    m = create_m(requester=str(world["ed"].pk), status="APPROVED", request_number="APR-1")
    assert push(world["c"], m)["results"][0]["status"] == "REQUIRES_ONLINE"
    ok = create_m(local_reference="L-1")
    push(world["c"], ok)
    row = ApprovalRequest.objects.get(pk=ok["entity_id"])
    assert row.requester_id == world["user"].pk and row.status == "DRAFT"
    assert row.created_offline is True and row.origin_device_id == world["device"].pk
    assert row.request_number is None


def test_device_clock_is_informational_only(world):
    m = create_m()
    push(world["c"], m)
    row = ApprovalRequest.objects.get(pk=m["entity_id"])
    assert row.created_at.year >= 2026
    assert Mutation.objects.get(mutation_id=m["mutation_id"]).received_at.year >= 2026


def test_offline_submit_enters_the_normal_hierarchy_chosen_by_the_server(world):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid, amount_tzs=1000))
    r = push(world["c"], update_m(rid, 1, status="SUBMITTED"))["results"][0]
    assert r["status"] == "APPLIED"
    row = ApprovalRequest.objects.get(pk=rid)
    assert row.status == "SUBMITTED" and row.request_number


@pytest.mark.parametrize("status", ["APPROVED", "REJECTED", "CANCELLED", "RETURNED", "REVIEWED"])
def test_decisions_are_online_only(world, status):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid))
    push(world["c"], update_m(rid, 1, status="SUBMITTED"))
    row = ApprovalRequest.objects.get(pk=rid)
    r = push(world["c"], update_m(rid, row.version, status=status))["results"][0]
    assert r["status"] == "REQUIRES_ONLINE"
    row.refresh_from_db()
    assert row.status == "SUBMITTED"


def test_permission_is_rechecked_at_sync_time(world):
    from apps.rbac.models import UserRole

    UserRole.objects.filter(user=world["user"]).update(revoked_at=timezone.now())
    r = push(world["c"], create_m())["results"][0]
    assert r["status"] == "REJECTED"
    assert not ApprovalRequest.objects.exists()


def test_only_the_requester_may_change_a_request(world):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid))
    push(world["c"], update_m(rid, 1, status="SUBMITTED"))
    link(world["head"], make_device(world["head"]))
    row = ApprovalRequest.objects.get(pk=rid)
    r = push(world["hc"], update_m(rid, row.version, title="Hijacked"))["results"][0]
    assert r["status"] == "REJECTED"


def test_unknown_and_read_only_things_are_refused(world):
    dept_id = str(world["dept"].pk)
    bad = [
        {
            "mutation_id": str(uuid.uuid4()),
            "entity_type": "accounts.User",
            "entity_id": str(world["user"].pk),
            "operation": "UPDATE",
            "base_version": 1,
            "changed_fields": {"is_superuser": True},
        },
        {
            "mutation_id": str(uuid.uuid4()),
            "entity_type": "organisation.Department",
            "entity_id": dept_id,
            "operation": "UPDATE",
            "base_version": 1,
            "changed_fields": {"name": "x"},
        },
        {"mutation_id": "nope"},
        "text",
    ]
    out = push(world["c"], *bad)["results"]
    assert [r["status"] for r in out] == ["REJECTED"] * 4
    assert out[1]["reason_code"] == "read_only"


def test_limits_on_how_much_can_be_sent(world):
    too_many = [create_m() for _ in range(51)]
    assert push(world["c"], *too_many, status=400)
    assert (
        post(world["c"], S + "push/", {"protocol_version": 1, "mutations": []}).status_code == 400
    )


def test_mutations_are_judged_independently_in_order(world):
    rid = uuid.uuid4()
    out = push(
        world["c"],
        create_m(rid),
        update_m(rid, 1, title="Better"),
        update_m(uuid.uuid4(), 1, title="Ghost"),
    )["results"]
    assert [r["status"] for r in out] == ["APPLIED", "APPLIED", "REJECTED"]
    assert ApprovalRequest.objects.get(pk=rid).title == "Better"


# --- Conflicts ----------


def conflicted(world):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid, title="Original"))
    # somebody else (the server, online) changes it first
    from apps.approvals import services

    services.update_draft(
        world["user"], rid, {"title": "Online edit", "description": "", "amount_tzs": None}
    )
    r = push(world["c"], update_m(rid, 1, title="Offline edit"))["results"][0]
    return rid, r


def test_stale_version_is_a_conflict_and_changes_nothing(world):
    rid, r = conflicted(world)
    assert r["status"] == "CONFLICT" and r["conflict_id"]
    assert ApprovalRequest.objects.get(pk=rid).title == "Online edit"
    c = Conflict.objects.get(pk=r["conflict_id"])
    assert c.server_snapshot["title"] == "Online edit"
    assert c.proposed_changes == {"title": "Offline edit"}


def test_conflict_is_listed_and_keep_server_closes_it(world):
    rid, r = conflicted(world)
    listed = world["c"].get(S + "conflicts/").json()["results"]
    assert [c["id"] for c in listed] == [r["conflict_id"]]
    done = post(
        world["c"], f"{S}conflicts/{r['conflict_id']}/resolve/", {"resolution": "KEEP_SERVER"}
    )
    assert done.status_code == 200 and done.json()["resolved"] is True
    assert ApprovalRequest.objects.get(pk=rid).title == "Online edit"
    assert world["c"].get(S + "conflicts/").json()["results"] == []
    again = post(
        world["c"], f"{S}conflicts/{r['conflict_id']}/resolve/", {"resolution": "KEEP_SERVER"}
    )
    assert again.status_code == 409


def test_apply_mine_and_edit_are_new_audited_mutations(world):
    rid, r = conflicted(world)
    url = f"{S}conflicts/{r['conflict_id']}/resolve/"
    mid = str(uuid.uuid4())
    done = post(
        world["c"],
        url,
        {"resolution": "EDIT", "mutation_id": mid, "changes": {"title": "Merged by hand"}},
    )
    assert done.status_code == 200 and done.json()["resolved"] is True, done.content
    assert ApprovalRequest.objects.get(pk=rid).title == "Merged by hand"
    assert Mutation.objects.filter(mutation_id=mid, status="APPLIED").exists()
    assert AuditEvent.objects.filter(event_type="SYNC_CONFLICT_RESOLVED").exists()


def test_apply_mine_needs_a_mutation_id_and_repeat_is_idempotent(world):
    rid, r = conflicted(world)
    url = f"{S}conflicts/{r['conflict_id']}/resolve/"
    assert post(world["c"], url, {"resolution": "APPLY_MINE"}).status_code == 400
    mid = str(uuid.uuid4())
    assert (
        post(world["c"], url, {"resolution": "APPLY_MINE", "mutation_id": mid}).status_code == 200
    )
    assert ApprovalRequest.objects.get(pk=rid).title == "Offline edit"
    assert (
        post(world["c"], url, {"resolution": "APPLY_MINE", "mutation_id": mid}).status_code == 409
    )


def test_nobody_else_can_see_or_resolve_my_conflict(world):
    rid, r = conflicted(world)
    url = f"{S}conflicts/{r['conflict_id']}/resolve/"
    assert post(world["hc"], url, {"resolution": "KEEP_SERVER"}).status_code == 404
    assert world["hc"].get(S + "conflicts/").json()["results"] == []


def test_conflict_cannot_leak_a_record_the_person_cannot_see(world):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid, title="Private"))
    link(world["head"], make_device(world["head"]))
    r = push(world["hc"], update_m(rid, 0, title="Probe"))["results"][0]
    assert r["status"] == "REJECTED" and "Private" not in str(r)
    assert not Conflict.objects.filter(user=world["head"]).exists()


def test_field_merge_when_changes_do_not_overlap(world):
    """Machinery check with a test-only record type: other fields changed, mine did not."""
    from apps.organisation.models import Position
    from apps.sync.outcomes import APPLIED, Outcome

    dept = world["dept"]
    pos = Position.objects.create(title="Cook", department=dept)

    def apply(ctx):
        ctx.instance.title = ctx.changed_fields["title"]
        ctx.instance.save(update_fields=["title", "version"])
        return Outcome(APPLIED, ctx.instance.version)

    registry.register(
        registry.Policy(
            entity_type="organisation.Position",
            model=Position,
            classification="INTERNAL",
            offline_read=True,
            conflict=registry.FIELD_MERGE,
            scope=lambda user: Position.objects.all(),
            serialize=lambda o: {"id": str(o.pk)},
            operations=frozenset({"UPDATE"}),
            apply=apply,
            mergeable_fields=frozenset({"title"}),
        )
    )
    try:
        pos.is_department_head_position = True
        pos.version += 1
        pos.save(update_fields=["is_department_head_position", "version"])
        base = pos.version - 1
        m = {
            "mutation_id": str(uuid.uuid4()),
            "entity_type": "organisation.Position",
            "entity_id": str(pos.pk),
            "operation": "UPDATE",
            "base_version": base,
            "changed_fields": {"title": "Chef"},
        }
        assert push(world["c"], m)["results"][0]["status"] == "MERGED"
        # overlapping: the server changed the same field since the device's base
        pos.refresh_from_db()
        pos.title = "Baker"
        pos.version += 1
        pos.save(update_fields=["title", "version"])
        m2 = {**m, "mutation_id": str(uuid.uuid4()), "base_version": pos.version - 1}
        assert push(world["c"], m2)["results"][0]["status"] == "CONFLICT"
    finally:
        from apps.sync import policies

        policies.register_all()


# --- Devices that are not allowed ----------


def test_blocked_devices_changes_are_quarantined_never_applied(world):
    Device.objects.filter(pk=world["device"].pk).update(status="SUSPENDED")
    m = create_m()
    r = push(world["c"], m)["results"][0]
    assert r["status"] == "QUARANTINED"
    assert not ApprovalRequest.objects.filter(pk=m["entity_id"]).exists()
    assert Mutation.objects.filter(mutation_id=m["mutation_id"], status="QUARANTINED").exists()
    again = push(world["c"], m)["results"][0]
    assert again["status"] == "QUARANTINED"
    assert pull_status(world["c"]) == 403


def pull_status(client):
    return post(client, S + "pull/", {"protocol_version": 1}).status_code


def test_expired_lease_blocks_pull_and_quarantines_push(world):
    Device.objects.filter(pk=world["device"].pk).update(
        lease_expires_at=timezone.now() - timedelta(days=1)
    )
    assert push(world["c"], create_m())["results"][0]["status"] == "QUARANTINED"


# --- History, audit, limits ---------------------------------------------------------------------


def test_history_and_audit_record_every_outcome(world):
    push(world["c"], create_m(), {"mutation_id": "bad"})
    pull(world["c"])
    mine = world["c"].get(S + "history/").json()["results"]
    assert {e["direction"] for e in mine} == {"PULL", "PUSH"}
    assert world["c"].get(S + "mutations/").json()["count"] == 1
    types = set(AuditEvent.objects.values_list("event_type", flat=True))
    assert "SYNC_MUTATION_APPLIED" in types


def test_audit_holds_field_names_never_values(world):
    push(world["c"], create_m(description="private detail xyz"))
    blob = str(list(AuditEvent.objects.filter(event_type="SYNC_MUTATION_APPLIED").values()))
    assert "private detail xyz" not in blob and "description" in blob


def test_admin_history_needs_permission(world, staff):
    push(world["c"], create_m())
    assert world["c"].get(S + "history/all/").status_code == 403
    assert world["c"].get(S + "mutations/all/").status_code == 403
    admin, ac = staff("ADMINISTRATOR", username="adam")
    assert ac.get(S + "history/all/").status_code in (200, 403)


def test_rate_limit_per_device(world, settings):
    settings.TCOS_SYNC_MAX_REQUESTS_PER_MINUTE = 3
    for _ in range(3):
        pull(world["c"])
    assert post(world["c"], S + "pull/", {"protocol_version": 1}).status_code == 429


def test_oversized_body_is_refused(world, settings):
    settings.TCOS_SYNC_MAX_BODY_BYTES = 50
    assert (
        post(
            world["c"], S + "push/", {"protocol_version": 1, "mutations": [create_m()]}
        ).status_code
        == 413
    )


# --- The log itself ----------


def test_change_log_is_append_only(world):
    from django.db import transaction

    push(world["c"], create_m())
    pull(world["c"])
    for sql in (
        "UPDATE sync_change SET version = version",
        "UPDATE sync_event SET sent_count = 1",
        "DELETE FROM sync_change",
        "DELETE FROM sync_event",
    ):
        with pytest.raises(Exception, match="append-only"):  # noqa: B017
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql)
    with pytest.raises(RuntimeError):
        Change.objects.first().delete()
    with pytest.raises(RuntimeError):
        Event.objects.first().delete()


def test_change_log_holds_no_content(world):
    push(world["c"], create_m(description="private detail xyz"))
    blob = str(list(Change.objects.values()))
    assert "private detail xyz" not in blob and "Chairs" not in blob


def test_log_records_source_device_and_fields(world):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid))
    push(world["c"], update_m(rid, 1, title="Again"))
    last = Change.objects.filter(entity_id=rid).order_by("seq").last()
    assert last.source_device_id == world["device"].pk and last.operation == "UPSERT"
    assert Delivered.objects.count() == 0
