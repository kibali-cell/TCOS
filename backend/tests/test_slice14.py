"""Slice 14: medical records for children (D-130, D-131)."""

from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.audit.models import AuditEvent
from apps.core import documents as store
from apps.medical.models import Consultation
from tests.conftest import patch, post

pytestmark = pytest.mark.django_db

KIDS = "/api/v1/children/"
MED = "/api/v1/medical/"
TODAY = date.today()


def iso(days):
    return (TODAY + timedelta(days=days)).isoformat()


@pytest.fixture
def world(staff):
    out = {}
    for key, role in (
        ("sw", "SOCIAL_WELFARE_OFFICER"),
        ("med", "MEDICAL_OFFICER"),
        ("ed", "EXECUTIVE_DIRECTOR"),
        ("lead", "SAFEGUARDING_LEAD"),
        ("edu", "EDUCATION_OFFICER"),
        ("admin", "ADMINISTRATOR"),
        ("hr", "HR_OFFICER"),
    ):
        user, client = staff(role, username=f"{key}user")
        out[key], out[key + "c"] = user, client
    return out


@pytest.fixture
def child(world):
    r = post(
        world["swc"],
        KIDS,
        {"first_name": "Test", "last_name": "Child", "date_of_birth": "2015-03-02", "sex": "F"},
    )
    assert r.status_code == 201, r.content
    return r.json()


def rec(child):
    return f"{MED}children/{child['id']}/"


def consult(client, child, **extra):
    body = {
        "seen_on": iso(0),
        "kind": "ILLNESS",
        "complaint": "Fever for two days (fictional).",
        "diagnosis": "Malaria, uncomplicated (fictional).",
        **extra,
    }
    return post(client, rec(child) + "consultations/", body)


def test_the_medical_officer_reads_a_record_and_it_is_audited(world, child):
    response = world["medc"].get(rec(child))
    assert response.status_code == 200
    body = response.json()
    assert body["child"]["admission_number"] == child["admission_number"]
    assert body["profile"]["version"] == 0 and body["consultations"] == []
    event = AuditEvent.objects.filter(event_type="MEDICAL_VIEWED").latest("occurred_at")
    assert event.actor_id == world["med"].pk
    assert child["admission_number"] in str(event.metadata)
    assert "Test" not in str(event.metadata)


@pytest.mark.parametrize("key", ["swc", "edc", "leadc", "educ", "adminc", "hrc"])
def test_nobody_else_can_open_a_medical_record(world, child, key):
    # Not the welfare team, not the Executive Director, not the safeguarding lead, not admin/HR.
    assert world[key].get(rec(child)).status_code in (403, 404)
    assert consult(world[key], child).status_code in (403, 404)
    assert world[key].get(MED + "due/").status_code == 403


def test_the_medical_officer_cannot_read_the_welfare_record(world, child):
    assert world["medc"].get(f"{KIDS}{child['id']}/").json()["tiers"]["welfare"] is False


def test_profile_updates_are_versioned_and_audited_without_content(world, child):
    r = patch(world["medc"], rec(child) + "profile/", {"allergies": "Penicillin (fictional)"})
    assert r.status_code == 200 and r.json()["version"] == 2
    version = r.json()["version"]
    stale = patch(world["medc"], rec(child) + "profile/", {"notes": "x", "version": version + 5})
    assert stale.status_code == 400
    fresh = patch(world["medc"], rec(child) + "profile/", {"blood_group": "O+", "version": version})
    assert fresh.status_code == 200 and fresh.json()["version"] == version + 1
    for event in AuditEvent.objects.filter(event_type="MEDICAL_PROFILE_UPDATED"):
        assert "Penicillin" not in str(event.metadata)


def test_a_consultation_is_recorded_with_its_author_and_no_clinical_text_in_audit(world, child):
    r = consult(world["medc"], child, follow_up_on=iso(7))
    assert r.status_code == 201, r.content
    assert r.json()["author"]
    event = AuditEvent.objects.filter(event_type="MEDICAL_RECORD_ADDED").latest("occurred_at")
    assert "Malaria" not in str(event.metadata) and "Fever" not in str(event.metadata)
    body = world["medc"].get(rec(child)).json()
    assert body["consultations"][0]["diagnosis"].startswith("Malaria")


def test_validation_rules(world, child):
    mc = world["medc"]
    assert consult(mc, child, seen_on=iso(3)).status_code == 400  # future visit
    assert consult(mc, child, follow_up_on=iso(-3)).status_code == 400  # before the visit
    assert consult(mc, child, complaint="  ").status_code == 400
    imm = rec(child) + "immunisations/"
    assert (
        post(mc, imm, {"vaccine": "BCG", "given_on": iso(-1), "next_due_on": iso(-2)}).status_code
        == 400
    )
    meas = rec(child) + "measurements/"
    assert post(mc, meas, {"measured_on": iso(0)}).status_code == 400  # needs a value
    assert post(mc, meas, {"measured_on": iso(0), "weight_kg": "900"}).status_code == 400
    assert (
        post(
            mc, meas, {"measured_on": iso(0), "weight_kg": "21.5", "height_cm": "118.0"}
        ).status_code
        == 201
    )


def test_a_correction_points_at_the_original_and_must_be_the_same_child(world, child):
    mc = world["medc"]
    first = consult(mc, child).json()
    fixed = consult(mc, child, corrects=first["id"], diagnosis="Corrected (fictional).")
    assert fixed.status_code == 201 and fixed.json()["corrects"] == first["id"]
    other = post(
        world["swc"],
        KIDS,
        {"first_name": "Other", "last_name": "Kid", "date_of_birth": "2014-01-01", "sex": "M"},
    ).json()
    assert consult(mc, other, corrects=first["id"]).status_code == 400


@pytest.mark.parametrize(
    "table", ["medical_consultation", "medical_immunisation", "medical_measurement"]
)
def test_clinical_entries_cannot_be_changed_or_deleted_even_directly(world, child, table):
    mc = world["medc"]
    post(mc, rec(child) + "immunisations/", {"vaccine": "BCG", "given_on": iso(-1)})
    post(mc, rec(child) + "measurements/", {"measured_on": iso(0), "weight_kg": "20"})
    consult(mc, child)
    column = {"medical_consultation": "complaint", "medical_immunisation": "vaccine"}.get(
        table, "measured_on"
    )
    value = "'x'" if column != "measured_on" else "'2020-01-01'"
    for sql in (f"UPDATE {table} SET {column} = {value}", f"DELETE FROM {table}"):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)
    assert Consultation.objects.count() == 1


def test_medicines_can_be_stopped_once_with_a_reason_but_never_deleted(world, child):
    mc = world["medc"]
    r = post(
        mc,
        rec(child) + "medications/",
        {
            "medicine": "Amoxicillin",
            "dose": "250 mg",
            "frequency": "3 times a day",
            "started_on": iso(-2),
            "planned_end_on": iso(5),
        },
    )
    assert r.status_code == 201, r.content
    mid = r.json()["id"]
    stop = post(
        mc,
        f"{MED}medications/{mid}/stop/",
        {"stopped_on": iso(0), "reason": "Course finished early"},
    )
    assert stop.status_code == 200 and stop.json()["status"] == "STOPPED"
    again = post(mc, f"{MED}medications/{mid}/stop/", {"stopped_on": iso(0), "reason": "again"})
    assert again.status_code == 400
    with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM medical_medication")
    assert (
        not post(
            world["swc"], f"{MED}medications/{mid}/stop/", {"stopped_on": iso(0), "reason": "x"}
        ).status_code
        == 200
    )


def test_the_due_list_shows_follow_ups_and_doses_until_they_are_done(world, child):
    mc = world["medc"]
    consult(mc, child, seen_on=iso(-5), follow_up_on=iso(2))
    post(
        mc,
        rec(child) + "immunisations/",
        {"vaccine": "Measles", "dose": "1", "given_on": iso(-100), "next_due_on": iso(10)},
    )
    post(
        mc,
        rec(child) + "immunisations/",
        {"vaccine": "Polio", "given_on": iso(-100), "next_due_on": iso(90)},
    )  # beyond 30 days
    items = mc.get(MED + "due/").json()["results"]
    assert [i["kind"] for i in items] == ["FOLLOW_UP", "VACCINE_DUE"]
    assert items[0]["admission_number"] == child["admission_number"]
    # Giving the next dose clears the reminder.
    post(mc, rec(child) + "immunisations/", {"vaccine": "measles", "given_on": iso(0)})
    items = mc.get(MED + "due/").json()["results"]
    assert [i["kind"] for i in items] == ["FOLLOW_UP"]


def test_documents_follow_the_medical_key_only(world, child):
    policy = store.PARENTS["child_medical"]
    assert policy.can_view(world["med"], child["id"]) and policy.can_attach(
        world["med"], child["id"]
    )
    for key in ("sw", "ed", "lead", "edu", "admin", "hr"):
        assert not policy.can_view(world[key], child["id"])
        assert not policy.can_attach(world[key], child["id"])
    assert policy.default_classification == "CONFIDENTIAL"


def test_every_medical_table_is_child_sensitive_and_never_offline():
    from django.apps import apps

    models = list(apps.get_app_config("medical").get_models())
    assert len(models) == 5
    for model in models:
        policy = model.SYNC_POLICY
        assert policy["classification"] == "CHILD_SENSITIVE"
        assert policy["offline_read"] is False and policy["offline_write"] is False
