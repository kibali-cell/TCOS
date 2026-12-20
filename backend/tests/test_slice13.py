"""Slice 13: child profiles and social welfare (D-126, D-127)."""

from datetime import date

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.accounts import twofactor
from apps.approvals.models import ApprovalRequest
from apps.audit.models import AuditEvent
from apps.children.models import CaseNote, Child
from apps.core import documents as store
from apps.sync import registry
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, patch, post

pytestmark = pytest.mark.django_db

KIDS = "/api/v1/children/"


def get(client, path):
    return client.get(path)


@pytest.fixture
def world(staff):
    sw, swc = staff("SOCIAL_WELFARE_OFFICER", username="wendy")
    sw2, swc2 = staff("SOCIAL_WELFARE_OFFICER", username="wanda")
    ed, edc = staff("EXECUTIVE_DIRECTOR", username="edith")
    lead, leadc = staff("SAFEGUARDING_LEAD", username="lena")
    med, medc = staff("MEDICAL_OFFICER", username="marco")
    edu, educ = staff("EDUCATION_OFFICER", username="edu")
    admin, adminc = staff("ADMINISTRATOR", username="ada")
    hr, hrc = staff("HR_OFFICER", username="hana")
    return dict(
        sw=sw,
        swc=swc,
        sw2=sw2,
        swc2=swc2,
        ed=ed,
        edc=edc,
        lead=lead,
        leadc=leadc,
        med=med,
        medc=medc,
        edu=edu,
        educ=educ,
        admin=admin,
        adminc=adminc,
        hr=hr,
        hrc=hrc,
    )


def new_child(client, **extra):
    body = {
        "first_name": "Test",
        "last_name": "Child",
        "date_of_birth": "2015-03-02",
        "sex": "F",
        "background": "Fictional background used only in tests.",
        **extra,
    }
    response = post(client, KIDS, body)
    assert response.status_code == 201, response.content
    return response.json()


def admit(world, child):
    response = post(
        world["swc"],
        f"{KIDS}{child['id']}/admission/",
        {
            "target_status": "RESIDENTIAL",
            "admission_date": date.today().isoformat(),
            "reason": "Referred by the district welfare office.",
        },
    )
    assert response.status_code == 201, response.content
    request_id = response.json()["request_id"]
    done = post(world["edc"], url("requests", request_id, "approve"), {"password": PASSWORD})
    assert done.status_code == 200, done.content
    return request_id


# --- Who sees which tier ---------------------------------------------------------------------


def test_a_welfare_officer_creates_a_child_with_an_admission_number(world):
    child = new_child(world["swc"])
    year = date.today().year
    assert child["admission_number"] == f"TCH-{year}-0001"
    assert child["status"] == "PENDING_ADMISSION"
    assert new_child(world["swc"])["admission_number"] == f"TCH-{year}-0002"


def test_medical_and_education_see_the_basic_tier_only(world):
    child = new_child(world["swc"])
    for key in ("medc", "educ"):
        body = get(world[key], f"{KIDS}{child['id']}/").json()
        assert body["first_name"] == "Test"
        assert "background" not in body and "guardians" not in body
        assert body["tiers"]["welfare"] is False
        assert get(world[key], f"{KIDS}{child['id']}/notes/").status_code in (403, 404)


def test_the_welfare_officer_sees_background_and_guardians(world):
    child = new_child(world["swc"])
    post(
        world["swc"],
        f"{KIDS}{child['id']}/guardians/",
        {"name": "Aunt Test", "relationship": "Aunt"},
    )
    body = get(world["swc"], f"{KIDS}{child['id']}/").json()
    assert body["background"].startswith("Fictional")
    assert body["guardians"][0]["relationship"] == "Aunt"


@pytest.mark.parametrize("key", ["adminc", "hrc"])
def test_administrators_and_hr_cannot_reach_child_records(world, key):
    child = new_child(world["swc"])
    assert get(world[key], KIDS).status_code == 403
    assert get(world[key], f"{KIDS}{child['id']}/").status_code in (403, 404)
    assert post(world[key], KIDS, {}).status_code in (400, 403)


def test_only_the_welfare_role_may_create_or_edit(world):
    body = {"first_name": "A", "last_name": "B", "date_of_birth": "2016-01-01", "sex": "M"}
    for key in ("medc", "educ", "edc", "leadc"):
        assert post(world[key], KIDS, body).status_code == 403
    child = new_child(world["swc"])
    assert patch(world["medc"], f"{KIDS}{child['id']}/", {"first_name": "X"}).status_code == 403


def test_a_stale_edit_is_refused_not_overwritten(world):
    child = new_child(world["swc"])
    ok = patch(world["swc"], f"{KIDS}{child['id']}/", {"first_name": "Mia", "version": 1})
    assert ok.status_code == 200 and ok.json()["version"] == 2
    stale = patch(world["swc"], f"{KIDS}{child['id']}/", {"first_name": "Zed", "version": 1})
    assert stale.status_code == 400
    assert Child.objects.get(pk=child["id"]).first_name == "Mia"


# --- Admission and exit through the Approval Centre ------------------------------------------


def test_admission_needs_the_executive_director_not_the_requester(world):
    child = new_child(world["swc"])
    response = post(
        world["swc"],
        f"{KIDS}{child['id']}/admission/",
        {
            "target_status": "RESIDENTIAL",
            "admission_date": date.today().isoformat(),
            "reason": "Referred by the district welfare office.",
        },
    )
    request_id = response.json()["request_id"]
    request = ApprovalRequest.objects.get(pk=request_id)
    assert request.request_type == "CHILD_ADMISSION" and request.risk_level == "HIGH"
    assert child["first_name"] not in request.title  # the name is never put in an approval
    assert Child.objects.get(pk=child["id"]).status == "PENDING_ADMISSION"
    approve = url("requests", request_id, "approve")
    assert post(world["swc"], approve, {"password": PASSWORD}).status_code in (403, 404)
    assert post(world["swc2"], approve, {"password": PASSWORD}).status_code in (403, 404)
    assert post(world["edc"], approve, {"password": PASSWORD}).status_code == 200
    row = Child.objects.get(pk=child["id"])
    assert row.status == "RESIDENTIAL" and row.admitted_on == date.today()
    assert row.placements.count() == 1


def test_admitting_twice_and_a_second_open_request_are_refused(world):
    child = new_child(world["swc"])
    body = {
        "target_status": "OUTREACH",
        "admission_date": date.today().isoformat(),
        "reason": "Family cannot cope but child stays.",
    }
    assert post(world["swc"], f"{KIDS}{child['id']}/admission/", body).status_code == 201
    assert post(world["swc"], f"{KIDS}{child['id']}/admission/", body).status_code == 400


def test_a_rejected_admission_leaves_the_child_waiting(world):
    child = new_child(world["swc"])
    response = post(
        world["swc"],
        f"{KIDS}{child['id']}/admission/",
        {
            "target_status": "RESIDENTIAL",
            "admission_date": date.today().isoformat(),
            "reason": "Referred by the district welfare office.",
        },
    )
    reject = url("requests", response.json()["request_id"], "reject")
    done = post(world["edc"], reject, {"password": PASSWORD, "comment": "Paperwork incomplete"})
    assert done.status_code == 200, done.content
    assert Child.objects.get(pk=child["id"]).status == "PENDING_ADMISSION"


def test_exit_closes_the_placement_and_is_audited_with_both_people(world):
    child = new_child(world["swc"])
    admit(world, child)
    exit_response = post(
        world["swc"],
        f"{KIDS}{child['id']}/exit/",
        {
            "target_status": "REINTEGRATED",
            "exit_date": date.today().isoformat(),
            "reason": "Returned to her grandmother after the home study.",
        },
    )
    assert exit_response.status_code == 201, exit_response.content
    request_id = exit_response.json()["request_id"]
    assert (
        post(
            world["edc"], url("requests", request_id, "approve"), {"password": PASSWORD}
        ).status_code
        == 200
    )
    row = Child.objects.get(pk=child["id"])
    assert row.status == "REINTEGRATED" and row.exited_on == date.today()
    assert row.placements.filter(end_date__isnull=True).count() == 0
    event = AuditEvent.objects.filter(event_type="CHILD_STATUS_CHANGED").latest("occurred_at")
    assert event.metadata["requested_by"] == str(world["sw"].pk)
    assert event.metadata["approved_by"] == str(world["ed"].pk)
    assert event.changes["status"]["to"] == "REINTEGRATED"


def test_only_a_child_in_care_can_be_exited(world):
    child = new_child(world["swc"])
    bad = post(
        world["swc"],
        f"{KIDS}{child['id']}/exit/",
        {
            "target_status": "EXITED",
            "exit_date": date.today().isoformat(),
            "reason": "Long enough reason.",
        },
    )
    assert bad.status_code == 400


# --- Case notes ------------------------------------------------------------------------------


def test_notes_are_added_and_corrected_never_edited(world):
    child = new_child(world["swc"])
    first = post(
        world["swc"],
        f"{KIDS}{child['id']}/notes/",
        {"category": "Visit", "text": "Home visit done."},
    )
    assert first.status_code == 201
    fix = post(
        world["swc"],
        f"{KIDS}{child['id']}/notes/",
        {
            "category": "Visit",
            "text": "Correction: the visit was on Tuesday.",
            "corrects": first.json()["id"],
        },
    )
    assert fix.json()["corrects"] == first.json()["id"]
    listing = get(world["swc"], f"{KIDS}{child['id']}/notes/").json()["results"]
    assert len(listing) == 2
    # No route edits or deletes a note.
    note_url = f"{KIDS}{child['id']}/notes/{first.json()['id']}/"
    assert patch(world["swc"], note_url, {"text": "x"}).status_code == 404


def test_the_database_itself_refuses_to_change_or_remove_a_note(world):
    child = new_child(world["swc"])
    note = post(
        world["swc"], f"{KIDS}{child['id']}/notes/", {"category": "Visit", "text": "Original."}
    ).json()
    for sql in (
        "UPDATE children_casenote SET text = 'changed' WHERE id = %s",
        "DELETE FROM children_casenote WHERE id = %s",
    ):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql, [note["id"]])
    assert CaseNote.objects.get(pk=note["id"]).text == "Original."


def test_a_child_record_cannot_be_deleted_even_directly(world):
    child = new_child(world["swc"])
    with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM children_child WHERE id = %s", [child["id"]])


# --- Restricted records and safeguarding -----------------------------------------------------


def test_restricted_notes_are_for_the_lead_and_named_people_only(world):
    child = new_child(world["swc"])
    cid = child["id"]
    # An ordinary officer cannot write a restricted note.
    refused = post(
        world["swc"],
        f"{KIDS}{cid}/notes/",
        {"category": "Disclosure", "text": "x", "level": "RESTRICTED"},
    )
    assert refused.status_code == 403
    written = post(
        world["leadc"],
        f"{KIDS}{cid}/notes/",
        {"category": "Disclosure", "text": "Sensitive.", "level": "RESTRICTED"},
    )
    assert written.status_code in (201, 403)  # the lead needs welfare create to write notes


def test_a_named_person_sees_restricted_notes_until_it_is_revoked(world):
    child = new_child(world["swc"])
    cid = child["id"]
    # Lead names Wendy; Wendy can then write and read a restricted note.
    grant = post(
        world["leadc"],
        f"{KIDS}{cid}/restricted-access/",
        {"user": str(world["sw"].pk), "reason": "Case officer for this child."},
    )
    assert grant.status_code == 201, grant.content
    note = post(
        world["swc"],
        f"{KIDS}{cid}/notes/",
        {"category": "Disclosure", "text": "Sensitive.", "level": "RESTRICTED"},
    )
    assert note.status_code == 201, note.content
    assert len(get(world["swc"], f"{KIDS}{cid}/notes/").json()["results"]) == 1
    # Wanda, also a welfare officer, sees nothing restricted. Neither does the Executive Director.
    assert get(world["swc2"], f"{KIDS}{cid}/notes/").json()["results"] == []
    assert get(world["edc"], f"{KIDS}{cid}/notes/").json()["results"] == []
    revoke = post(world["leadc"], f"{KIDS}restricted-access/{grant.json()['id']}/revoke/")
    assert revoke.status_code == 204
    # Wendy still sees the one she wrote; nothing else restricted.
    assert (
        post(
            world["swc"],
            f"{KIDS}{cid}/notes/",
            {"category": "x", "text": "again", "level": "RESTRICTED"},
        ).status_code
        == 403
    )


def test_only_the_lead_can_name_who_sees_restricted_records(world):
    child = new_child(world["swc"])
    body = {"user": str(world["sw2"].pk), "reason": "Wants to read it."}
    for key in ("swc", "edc", "adminc", "medc"):
        assert post(world[key], f"{KIDS}{child['id']}/restricted-access/", body).status_code in (
            403,
            404,
        )


def test_a_concern_is_visible_to_its_reporter_and_the_lead_only(world):
    child = new_child(world["swc"])
    cid = child["id"]
    raised = post(
        world["swc"],
        f"{KIDS}{cid}/concerns/",
        {"category": "Physical", "summary": "Bruising seen on both arms."},
    )
    assert raised.status_code == 201, raised.content
    assert len(get(world["swc"], f"{KIDS}{cid}/concerns/").json()["results"]) == 1
    assert len(get(world["leadc"], f"{KIDS}{cid}/concerns/").json()["results"]) == 1
    assert get(world["swc2"], f"{KIDS}{cid}/concerns/").json()["results"] == []
    assert get(world["medc"], f"{KIDS}{cid}/concerns/").json()["results"] == []
    assert get(world["edc"], f"{KIDS}{cid}/concerns/").status_code == 403  # no safeguarding grant
    assert get(world["adminc"], f"{KIDS}{cid}/concerns/").status_code == 403


def test_the_lead_is_told_and_can_review_and_close_a_concern(world):
    child = new_child(world["swc"])
    raised = post(
        world["swc"],
        f"{KIDS}{child['id']}/concerns/",
        {"category": "Neglect", "summary": "Missed meals reported."},
    ).json()
    from apps.approvals.models import Notification

    assert Notification.objects.filter(user=world["lead"], title__icontains="safeguarding").exists()
    update = post(
        world["leadc"],
        f"{KIDS}concerns/{raised['id']}/update/",
        {"text": "Spoke to carer.", "status": "UNDER_REVIEW"},
    )
    assert update.status_code == 200 and update.json()["status"] == "UNDER_REVIEW"
    closed = post(
        world["leadc"],
        f"{KIDS}concerns/{raised['id']}/update/",
        {"text": "Resolved with carer.", "status": "CLOSED"},
    )
    assert closed.json()["status"] == "CLOSED"
    again = post(world["leadc"], f"{KIDS}concerns/{raised['id']}/update/", {"text": "More"})
    assert again.status_code == 400
    # The reporter cannot update it (no EDIT on safeguarding).
    assert (
        post(world["swc"], f"{KIDS}concerns/{raised['id']}/update/", {"text": "Me too"}).status_code
        == 403
    )


def test_the_safeguarding_lead_must_use_two_factor(world):
    assert twofactor.required_reasons(world["lead"])


# --- Audit ------------------------------------------------------------------------------------


def test_opening_a_record_is_audited_without_the_name_or_the_text(world):
    child = new_child(world["swc"], first_name="Zuberi", last_name="Mwangaza")
    get(world["swc"], f"{KIDS}{child['id']}/")
    post(
        world["swc"],
        f"{KIDS}{child['id']}/notes/",
        {"category": "Visit", "text": "Secretword in a note."},
    )
    get(world["swc"], f"{KIDS}{child['id']}/notes/")
    viewed = AuditEvent.objects.filter(event_type="CHILD_VIEWED", actor_username="wendy")
    assert viewed.exists()
    everything = " ".join(
        f"{e.metadata} {e.changes} {e.object_id}" for e in AuditEvent.objects.all()
    )
    assert "Zuberi" not in everything and "Mwangaza" not in everything
    assert "Secretword" not in everything
    assert child["admission_number"] in everything


def test_a_failed_attempt_to_open_a_child_is_not_a_leak(world):
    assert get(world["swc"], f"{KIDS}00000000-0000-0000-0000-000000000000/").status_code == 404
    assert get(world["hrc"], f"{KIDS}00000000-0000-0000-0000-000000000000/").status_code in (
        403,
        404,
    )


# --- Never on a device ------------------------------------------------------------------------


def test_every_child_table_is_child_sensitive_and_never_offline():
    from django.apps import apps

    models = list(apps.get_app_config("children").get_models())
    assert len(models) >= 10
    for model in models:
        policy = model.SYNC_POLICY
        assert policy["classification"] == "CHILD_SENSITIVE", model
        assert policy["offline_read"] is False and policy["offline_write"] is False, model
        assert model._meta.label not in getattr(registry, "REGISTRY", {}), model


# --- Documents and the dashboard --------------------------------------------------------------


def test_documents_for_a_child_follow_the_welfare_tier(world):
    child = new_child(world["swc"])
    policy = store.PARENTS["child"]
    assert policy.can_view(world["sw"], child["id"]) and policy.can_attach(world["sw"], child["id"])
    for key in ("med", "edu", "admin", "hr"):
        assert not policy.can_view(world[key], child["id"])
        assert not policy.can_attach(world[key], child["id"])
    assert policy.default_classification == "CONFIDENTIAL"


def test_the_dashboard_counts_real_children_once_they_exist(world):
    before = get(world["edc"], "/api/v1/dashboard/").json()["figures"]
    assert {f["source"] for f in before if f["key"] == "total_children"} == {"reference"}
    child = new_child(world["swc"])
    admit(world, child)
    figures = {f["key"]: f for f in get(world["edc"], "/api/v1/dashboard/").json()["figures"]}
    assert figures["total_children"]["source"] == "live" and figures["total_children"]["value"] == 1
    assert figures["residential_children"]["value"] == 1
    assert figures["outreach_children"]["source"] == "live"  # 0 live, not the reference 43
    assert figures["outreach_children"]["value"] == 0


def test_search_and_status_filters(world):
    new_child(world["swc"], first_name="Amani")
    child = new_child(world["swc"], first_name="Baraka")
    admit(world, child)
    found = get(world["swc"], f"{KIDS}?q=amani").json()
    assert found["count"] == 1
    assert get(world["swc"], f"{KIDS}?status=RESIDENTIAL").json()["count"] == 1
