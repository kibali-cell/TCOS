"""Slice 11: offline approval and financial controls.

The rule being proved: nothing raised or sent from a device can decide anything, choose its own
approver, or become final without a real online decision by someone else.
"""

import uuid
from datetime import timedelta

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.approvals import limits, services
from apps.approvals.models import ApprovalAction, ApprovalRequest, Notification
from apps.audit.models import AuditEvent
from apps.devices.models import Device, QuarantinedChange
from apps.organisation.models import ApprovalHierarchy
from apps.sync import pending_only
from apps.sync.models import Mutation
from tests.approvals_helpers import chain, new_department
from tests.conftest import PASSWORD, post
from tests.rbac_testapp.models import LedgerEntry
from tests.test_sync import create_m, link, make_device, push, update_m

pytestmark = pytest.mark.django_db

A = "/api/v1/approvals/"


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


def submit_offline(world, **fields):
    """What a device does: create a draft and submit it, as two queued changes."""
    rid = uuid.uuid4()
    push(world["c"], create_m(rid, **fields))
    out = push(world["c"], update_m(rid, 1, status="SUBMITTED"))
    assert out["results"][0]["status"] == "APPLIED", out
    return ApprovalRequest.objects.get(pk=rid)


def decide(client, request, action, **body):
    return post(client, f"{A}requests/{request.pk}/{action}/", body)


# --- 1. Risk levels ---------------------------------------------------------------------------


@pytest.mark.unratified_limits
def test_until_the_owner_ratifies_thresholds_any_amount_is_high(make_user):
    policy = limits.active_policy()
    assert policy is not None and not policy.is_ratified
    assert limits.thresholds_verified() is False
    assert limits.risk_for(1) == "HIGH"
    assert limits.risk_for(50_000) == "HIGH"
    assert limits.risk_for(None) == "LOW"  # no amount, nothing financial
    assert limits.risk_for(None, "PAYROLL") == "HIGH"
    policy.is_ratified = True
    policy.ratified_by = make_user("ratifier")
    policy.ratified_at = timezone.now()
    policy.save()
    assert limits.thresholds_verified() is True
    assert limits.risk_for(50_000) == "LOW"
    assert limits.risk_for(5_000_000) == "HIGH"


@pytest.mark.unratified_limits
def test_the_server_sets_the_risk_level_never_the_device(world):
    out = push(world["c"], create_m(amount_tzs=10, risk_level="LOW"))
    assert out["results"][0]["status"] == "REQUIRES_ONLINE"
    rid = uuid.uuid4()
    push(world["c"], create_m(rid, amount_tzs=10))
    push(world["c"], update_m(rid, 1, status="SUBMITTED"))
    assert ApprovalRequest.objects.get(pk=rid).risk_level == "HIGH"  # provisional tiers


# --- 2. Decisions are online only -------------------------------------------------------------


def test_a_forged_push_containing_a_decision_is_refused_every_time(world):
    row = submit_offline(world)
    version = row.version
    forged = [
        update_m(row.pk, version, status="APPROVED"),
        update_m(row.pk, version, status="REJECTED"),
        update_m(row.pk, version, status="UNDER_REVIEW"),
        update_m(row.pk, version, status="CANCELLED"),
        update_m(row.pk, version, decision="APPROVE"),
        update_m(row.pk, version, action="APPROVE", comment="ok"),
        update_m(row.pk, version, current_step=2),
        update_m(row.pk, version, approver_id=str(world["user"].pk)),
        {**update_m(row.pk, version), "operation": "ARCHIVE"},
        {**update_m(row.pk, version, status="APPROVED"), "entity_type": "approvals.ApprovalAction"},
        {**create_m(), "entity_type": "approvals.ApprovalAssignee"},
        {**create_m(), "entity_type": "approvals.TzsLimitPolicy"},
    ]
    for m in forged:
        result = push(world["c"], m)["results"][0]
        assert result["status"] == "REQUIRES_ONLINE", (m, result)
    row.refresh_from_db()
    assert row.status == "SUBMITTED" and row.current_step == 1
    assert not ApprovalAction.objects.filter(request=row, action__in=["APPROVE", "REJECT"]).exists()
    assert AuditEvent.objects.filter(event_type="SYNC_MUTATION_REFUSED").count() >= len(forged)
    # The refusal is recorded against each mutation so history shows it plainly.
    assert Mutation.objects.filter(status="REQUIRES_ONLINE").count() == len(forged)


def test_a_device_cannot_choose_its_approver_or_number(world):
    out = push(world["c"], create_m(approver_id=str(world["ed"].pk), request_number="REQ-1"))
    assert out["results"][0]["status"] == "REQUIRES_ONLINE"
    assert ApprovalRequest.objects.count() == 0


# --- 3. Offline submissions enter the normal workflow -----------------------------------------


def test_an_offline_request_cannot_reach_approved_without_real_online_decisions(world):
    row = submit_offline(world)
    assert row.status == "SUBMITTED" and row.created_offline is True
    assert row.origin_device_id == world["device"].pk
    assert [a.user_id for a in row.assignees.all()] == [world["head"].pk]
    # Not the requester, and not someone who is not the step's approver.
    assert decide(world["c"], row, "approve").status_code == 403
    assert decide(world["ec"], row, "approve").status_code == 403
    row.refresh_from_db()
    assert row.status == "SUBMITTED"
    # The server-resolved approvers decide, online, in order.
    assert decide(world["hc"], row, "approve").status_code == 200
    row.refresh_from_db()
    assert row.status == "UNDER_REVIEW" and row.current_step == 2
    assert decide(world["ec"], row, "approve").status_code == 200
    row.refresh_from_db()
    assert row.status == "APPROVED"


def test_self_approval_fails_for_an_offline_created_request(world, staff):
    # The requester also holds a role that could approve: still refused.
    from tests.conftest import give_role

    give_role(world["user"], "EXECUTIVE_DIRECTOR")
    row = submit_offline(world)
    r = decide(world["c"], row, "approve")
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "self_decision"
    assert decide(world["c"], row, "reject", comment="no").status_code == 403
    assert decide(world["c"], row, "review").status_code == 403


def test_changing_the_hierarchy_while_a_request_is_queued_changes_the_approver(world):
    rid = uuid.uuid4()
    push(world["c"], create_m(rid))  # the draft reached the server...
    ApprovalHierarchy.objects.filter(
        department=world["dept"]
    ).delete()  # ...then the organisation changed
    chain(world["dept"], ("ROLE", "EXECUTIVE_DIRECTOR"))
    out = push(world["c"], update_m(rid, 1, status="SUBMITTED"))  # ...and the submit arrives
    assert out["results"][0]["status"] == "APPLIED"
    row = ApprovalRequest.objects.get(pk=rid)
    assert [a.user_id for a in row.assignees.all()] == [world["ed"].pk]
    assert decide(world["hc"], row, "approve").status_code in (403, 404)  # old approver is out


def test_approvers_are_told_an_offline_request_has_arrived(world):
    row = submit_offline(world)
    note = Notification.objects.get(user=world["head"], request=row)
    assert "arrived from an offline device" in note.title
    action = ApprovalAction.objects.get(request=row, action="SUBMIT")
    assert "offline" in action.comment
    event = AuditEvent.objects.filter(event_type="APPROVAL_SUBMITTED").latest("occurred_at")
    assert event.metadata.get("via") == "offline_sync"


# --- 4. High-risk decisions need fresh online re-authentication -------------------------------


@pytest.fixture
def high(world):
    row = submit_offline(world, amount_tzs=9_000_000)
    assert row.risk_level == "HIGH"
    return row


def test_a_high_risk_decision_without_recent_reauthentication_is_refused(world, high):
    r = decide(world["hc"], high, "approve")
    assert r.status_code == 400 and "password" in r.json()["error"]["details"]
    assert decide(world["hc"], high, "approve", password="wrong").status_code == 400
    high.refresh_from_db()
    assert high.status == "SUBMITTED"


def test_reauthenticating_online_lets_a_high_risk_decision_through_for_a_while(world, high):
    assert post(world["hc"], "/api/v1/auth/reauth/", {"password": "wrong"}).status_code == 400
    assert AuditEvent.objects.filter(event_type="REAUTH_FAILED").exists()
    ok = post(world["hc"], "/api/v1/auth/reauth/", {"password": PASSWORD})
    assert ok.status_code == 200 and ok.json()["valid_for_seconds"] == 300
    assert AuditEvent.objects.filter(event_type="REAUTH_CONFIRMED").exists()
    assert decide(world["hc"], high, "approve").status_code == 200


def test_an_old_reauthentication_does_not_count(world, high, settings):
    post(world["hc"], "/api/v1/auth/reauth/", {"password": PASSWORD})
    session = world["hc"].session
    session["reauth_at"] = (timezone.now() - timedelta(minutes=6)).timestamp()
    session.save()
    assert decide(world["hc"], high, "approve").status_code == 400
    settings.TCOS_REAUTH_MINUTES = 10  # configurable
    assert decide(world["hc"], high, "approve").status_code == 200


def test_confirming_the_password_with_the_decision_itself_also_works(world, high):
    assert decide(world["hc"], high, "approve", password=PASSWORD).status_code == 200


def test_reauthentication_of_one_person_does_not_help_another(world, high):
    post(world["ec"], "/api/v1/auth/reauth/", {"password": PASSWORD})
    assert decide(world["hc"], high, "approve").status_code == 400


# --- 5. The pending-only policy for financial records -----------------------------------------

LEDGER = "rbac_testapp.LedgerEntry"


def ledger_m(entity_id=None, op="CREATE", base=None, **fields):
    return {
        "mutation_id": str(uuid.uuid4()),
        "entity_type": LEDGER,
        "entity_id": str(entity_id or uuid.uuid4()),
        "operation": op,
        "base_version": base,
        "changed_fields": fields,
    }


def test_a_record_raised_on_a_device_is_created_pending_and_flagged(world):
    eid = uuid.uuid4()
    out = push(world["c"], ledger_m(eid, description="Fuel", amount_tzs=40_000))
    assert out["results"][0]["status"] == "APPLIED"
    entry = LedgerEntry.objects.get(pk=eid)
    assert entry.status == pending_only.PENDING
    assert entry.created_offline and entry.origin_device_id == world["device"].pk
    assert entry.approved_by is None


@pytest.mark.parametrize(
    "extra",
    [
        {"status": "APPROVED"},
        {"approved_by": "x"},
        {"approved_by_id": "x"},
        {"approved_at": "2026-01-01T00:00:00Z"},
        {"approver_id": "x"},
        {"posted": True},
        {"balance": 1},
    ],
)
def test_a_device_cannot_make_a_financial_record_final(world, extra):
    out = push(world["c"], ledger_m(description="Fuel", amount_tzs=1, **extra))
    assert out["results"][0]["status"] == "REQUIRES_ONLINE"
    assert LedgerEntry.objects.count() == 0


def test_a_pending_record_is_editable_only_until_it_is_decided(world):
    eid = uuid.uuid4()
    push(world["c"], ledger_m(eid, description="Fuel", amount_tzs=1))
    edit = push(world["c"], ledger_m(eid, "UPDATE", 1, amount_tzs=2))
    assert edit["results"][0]["status"] == "APPLIED"
    assert LedgerEntry.objects.get(pk=eid).amount_tzs == 2
    entry = LedgerEntry.objects.get(pk=eid)
    forged = push(world["c"], ledger_m(eid, "UPDATE", entry.version, status="APPROVED"))
    assert forged["results"][0]["status"] == "REQUIRES_ONLINE"
    pending_only.approve_record(LedgerEntry.objects.get(pk=eid), world["head"])
    entry = LedgerEntry.objects.get(pk=eid)
    late = push(world["c"], ledger_m(eid, "UPDATE", entry.version, amount_tzs=999))
    assert late["results"][0]["status"] == "REJECTED"
    assert LedgerEntry.objects.get(pk=eid).amount_tzs == 2


def test_a_record_never_becomes_final_without_an_approval_by_someone_else(world):
    eid = uuid.uuid4()
    push(world["c"], ledger_m(eid, description="Fuel", amount_tzs=1))
    entry = LedgerEntry.objects.get(pk=eid)
    from rest_framework.exceptions import PermissionDenied

    with pytest.raises(PermissionDenied):
        pending_only.approve_record(entry, world["user"])  # the person who raised it
    entry.refresh_from_db()
    assert entry.status == pending_only.PENDING
    # And the database itself refuses a final record with no approver, or a self-approval.
    for approver in (None, world["user"]):
        entry.status = pending_only.APPROVED
        entry.approved_by = approver
        with pytest.raises(IntegrityError), transaction.atomic():
            entry.save()
    entry.status = pending_only.PENDING
    entry.approved_by = None


# --- 6. Quarantine review: accept applies through the push rules, or discard -----------------


@pytest.fixture
def held(world, staff):
    """Rita's device is revoked; her queued create and submit are held, not applied."""
    rid = uuid.uuid4()
    Device.objects.filter(pk=world["device"].pk).update(status="REVOKED")
    out = push(world["c"], create_m(rid, title="Held chairs"), update_m(rid, 1, status="SUBMITTED"))
    assert [r["status"] for r in out["results"]] == ["QUARANTINED", "QUARANTINED"]
    assert ApprovalRequest.objects.count() == 0
    _admin, admin_client = staff("ADMINISTRATOR", username="reviewer")
    rows = list(QuarantinedChange.objects.order_by("received_at", "operation"))
    create = next(r for r in rows if r.operation == "CREATE")
    submit = next(r for r in rows if r.operation == "UPDATE")
    return {"rid": rid, "create": create, "submit": submit, "client": admin_client}


def decide_held(client, row, decision="ACCEPTED", note="Checked with the officer"):
    return post(
        client, f"/api/v1/devices/quarantine/{row.pk}/decide/", {"decision": decision, "note": note}
    )


def test_accepting_held_changes_applies_them_through_the_normal_rules(world, held):
    # Out of order is refused and stays held: the record does not exist yet.
    r = decide_held(held["client"], held["submit"])
    assert r.status_code == 400
    held["submit"].refresh_from_db()
    assert held["submit"].review_status == "PENDING"
    assert AuditEvent.objects.filter(event_type="QUARANTINE_APPLY_REFUSED").exists()
    # In order works.
    assert decide_held(held["client"], held["create"]).status_code == 200
    assert decide_held(held["client"], held["submit"]).status_code == 200
    row = ApprovalRequest.objects.get(pk=held["rid"])
    assert row.status == "SUBMITTED" and row.created_offline is True
    assert row.origin_device_id == world["device"].pk
    # The approver was chosen by the server now, and has been told.
    assert [a.user_id for a in row.assignees.all()] == [world["head"].pk]
    assert Notification.objects.filter(user=world["head"], request=row).exists()
    # Still not approved: the approval hierarchy is untouched.
    assert row.status != "APPROVED"
    held["create"].refresh_from_db()
    assert held["create"].review_status == "ACCEPTED" and held["create"].applied_at
    assert AuditEvent.objects.filter(event_type="QUARANTINE_APPLIED").count() == 2
    # The mutation's own record now says what happened.
    assert Mutation.objects.get(mutation_id=held["create"].mutation_id).status == "APPLIED"


def test_the_reviewer_cannot_be_the_device_owner_or_skip_the_reason(world, held):
    assert decide_held(world["c"], held["create"]).status_code in (401, 403)
    assert decide_held(held["client"], held["create"], note="").status_code == 400
    assert ApprovalRequest.objects.count() == 0


def test_a_held_decision_cannot_be_accepted_into_effect(world, staff):
    row = submit_offline(world)
    Device.objects.filter(pk=world["device"].pk).update(status="REVOKED")
    out = push(world["c"], update_m(row.pk, row.version, status="APPROVED"))
    assert out["results"][0]["status"] == "QUARANTINED"
    _a, admin = staff("ADMINISTRATOR", username="reviewer")
    held_row = QuarantinedChange.objects.get()
    assert decide_held(admin, held_row).status_code == 400
    row.refresh_from_db()
    assert row.status == "SUBMITTED"
    assert decide_held(admin, held_row, "DISCARDED", "Decisions are online only").status_code == 200


def test_accepting_after_the_person_lost_access_is_refused(world, held):
    world["user"].status = "INACTIVE"
    world["user"].save()
    assert decide_held(held["client"], held["create"]).status_code == 400
    assert ApprovalRequest.objects.count() == 0


def test_discarding_needs_a_reason_and_is_audited(world, held):
    assert decide_held(held["client"], held["create"], "DISCARDED", "").status_code == 400
    r = decide_held(held["client"], held["create"], "DISCARDED", "Not recognised")
    assert r.status_code == 200 and r.json()["review_status"] == "DISCARDED"
    assert ApprovalRequest.objects.count() == 0
    assert AuditEvent.objects.filter(event_type="QUARANTINE_DECIDED").exists()
    assert decide_held(held["client"], held["create"], "DISCARDED", "again").status_code == 409


def test_services_have_separate_decision_functions_that_the_sync_layer_never_calls():
    import inspect

    from apps.sync import policies
    from apps.sync import push as push_module

    source = inspect.getsource(policies) + inspect.getsource(push_module)
    for name in ("approvals.approve", "approvals.reject", "approvals.review"):
        assert name not in source
    assert callable(services.approve) and callable(services.reject)
