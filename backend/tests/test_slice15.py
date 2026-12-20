"""Slice 15: education records for children (D-136, D-137)."""

from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.audit.models import AuditEvent
from apps.core import documents as store
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, patch, post

pytestmark = pytest.mark.django_db

KIDS = "/api/v1/children/"
EDU = "/api/v1/education/"
TODAY = date.today()


def iso(days):
    return (TODAY + timedelta(days=days)).isoformat()


@pytest.fixture
def world(staff):
    out = {}
    for key, role in (
        ("sw", "SOCIAL_WELFARE_OFFICER"),
        ("edu", "EDUCATION_OFFICER"),
        ("ed", "EXECUTIVE_DIRECTOR"),
        ("med", "MEDICAL_OFFICER"),
        ("lead", "SAFEGUARDING_LEAD"),
        ("admin", "ADMINISTRATOR"),
        ("hr", "HR_OFFICER"),
        ("fin", "FINANCE_OFFICER"),
    ):
        user, client = staff(role, username=f"{key}user")
        out[key], out[key + "c"] = user, client
    return out


def make_child(world, dob="2015-03-02", admit=True, first="Test"):
    r = post(
        world["swc"],
        KIDS,
        {"first_name": first, "last_name": "Child", "date_of_birth": dob, "sex": "F"},
    )
    assert r.status_code == 201, r.content
    child = r.json()
    if admit:
        req = post(
            world["swc"],
            f"{KIDS}{child['id']}/admission/",
            {
                "target_status": "RESIDENTIAL",
                "admission_date": iso(-30),
                "reason": "Referred by the district welfare office.",
            },
        ).json()["request_id"]
        done = post(world["edc"], url("requests", req, "approve"), {"password": PASSWORD})
        assert done.status_code == 200, done.content
    return child


@pytest.fixture
def child(world):
    return make_child(world)


@pytest.fixture
def school(world):
    r = post(world["educ"], EDU + "schools/", {"name": "Uru Primary", "level": "PRIMARY"})
    assert r.status_code == 201, r.content
    return r.json()


def rec(child):
    return f"{EDU}children/{child['id']}/"


def enrol(client, child, school, **extra):
    body = {
        "school": school["id"],
        "class_name": "Standard 3",
        "year": TODAY.year,
        "started_on": iso(-20),
        **extra,
    }
    return post(client, rec(child) + "enrolments/", body)


def test_the_education_officer_reads_a_record_and_it_is_audited(world, child):
    r = world["educ"].get(rec(child))
    assert r.status_code == 200
    assert r.json()["child"]["admission_number"] == child["admission_number"]
    event = AuditEvent.objects.filter(event_type="EDUCATION_VIEWED").latest("occurred_at")
    assert event.actor_id == world["edu"].pk
    assert "Test" not in str(event.metadata)


def test_the_executive_director_may_read_but_not_write(world, child, school):
    assert world["edc"].get(rec(child)).status_code == 200
    assert enrol(world["edc"], child, school).status_code == 403
    assert patch(world["edc"], rec(child) + "profile/", {"learning_needs": "x"}).status_code == 403


@pytest.mark.parametrize("key", ["swc", "medc", "leadc", "adminc", "hrc", "finc"])
def test_other_roles_cannot_open_an_education_record(world, child, school, key):
    assert world[key].get(rec(child)).status_code in (403, 404)
    assert enrol(world[key], child, school).status_code in (403, 404)
    assert world[key].get(EDU + "attention/").status_code == 403


def test_only_children_in_care_can_be_enrolled_and_only_once(world, child, school):
    waiting = make_child(world, admit=False, first="Wait")
    assert enrol(world["educ"], waiting, school).status_code == 400
    assert enrol(world["educ"], child, school).status_code == 201
    again = enrol(world["educ"], child, school)
    assert again.status_code == 400  # one active school at a time
    unknown = enrol(world["educ"], child, {"id": "00000000-0000-4000-8000-000000000000"})
    assert unknown.status_code == 400


def test_ending_an_enrolment_then_moving_school(world, child, school):
    first = enrol(world["educ"], child, school).json()
    other = post(
        world["educ"], EDU + "schools/", {"name": "Moshi Secondary", "level": "SECONDARY"}
    ).json()
    bad = post(
        world["educ"],
        f"{EDU}enrolments/{first['id']}/end/",
        {"status": "TRANSFERRED", "ended_on": iso(-100), "reason": "x"},
    )
    assert bad.status_code == 400  # before the start
    ok = post(
        world["educ"],
        f"{EDU}enrolments/{first['id']}/end/",
        {"status": "TRANSFERRED", "ended_on": iso(-1), "reason": "Moved up"},
    )
    assert ok.status_code == 200 and ok.json()["status"] == "TRANSFERRED"
    assert (
        post(
            world["educ"],
            f"{EDU}enrolments/{first['id']}/end/",
            {"status": "WITHDRAWN", "ended_on": iso(0), "reason": "again"},
        ).status_code
        == 400
    )
    assert enrol(world["educ"], child, other).status_code == 201


def test_school_names_are_unique_and_creating_needs_education_rights(world, school):
    assert (
        post(
            world["educ"], EDU + "schools/", {"name": "uru primary", "level": "PRIMARY"}
        ).status_code
        == 400
    )
    assert (
        post(world["swc"], EDU + "schools/", {"name": "Z", "level": "PRIMARY"}).status_code == 403
    )


def test_assessments_validate_and_audit_without_scores(world, child, school):
    e = enrol(world["educ"], child, school).json()
    base = {
        "enrolment": e["id"],
        "year": TODAY.year,
        "term": 1,
        "subject": "Maths",
        "score": "72.5",
    }
    ok = post(world["educ"], rec(child) + "assessments/", base)
    assert ok.status_code == 201, ok.content
    assert (
        post(world["educ"], rec(child) + "assessments/", {**base, "score": "101"}).status_code
        == 400
    )
    assert post(world["educ"], rec(child) + "assessments/", {**base, "term": 4}).status_code == 400
    event = AuditEvent.objects.filter(event_type="EDUCATION_RECORD_ADDED").latest("occurred_at")
    assert "72.5" not in str(event.metadata) and "Maths" not in str(event.metadata)
    fixed = post(
        world["educ"],
        rec(child) + "assessments/",
        {**base, "score": "75", "corrects": ok.json()["id"]},
    )
    assert fixed.status_code == 201 and fixed.json()["corrects"] == ok.json()["id"]


def test_attendance_rules_and_latest_entry_wins(world, child, school):
    e = enrol(world["educ"], child, school).json()
    base = {
        "enrolment": e["id"],
        "year": TODAY.year,
        "term": 1,
        "days_open": 60,
        "days_present": 40,
    }
    assert (
        post(world["educ"], rec(child) + "attendance/", {**base, "days_present": 61}).status_code
        == 400
    )
    assert (
        post(
            world["educ"], rec(child) + "attendance/", {**base, "days_open": 0, "days_present": 0}
        ).status_code
        == 400
    )
    first = post(world["educ"], rec(child) + "attendance/", base).json()
    post(
        world["educ"],
        rec(child) + "attendance/",
        {**base, "days_present": 58, "corrects": first["id"]},
    )
    shown = world["educ"].get(rec(child)).json()["attendance"]
    assert len(shown) == 1 and shown[0]["days_present"] == 58


@pytest.mark.parametrize(
    "table,column,value",
    [
        ("education_assessment", "subject", "'x'"),
        ("education_attendance", "days_open", "1"),
    ],
)
def test_results_cannot_be_changed_or_deleted_even_directly(
    world, child, school, table, column, value
):
    e = enrol(world["educ"], child, school).json()
    post(
        world["educ"],
        rec(child) + "assessments/",
        {"enrolment": e["id"], "year": TODAY.year, "term": 1, "subject": "Maths", "score": "50"},
    )
    post(
        world["educ"],
        rec(child) + "attendance/",
        {"enrolment": e["id"], "year": TODAY.year, "term": 1, "days_open": 50, "days_present": 40},
    )
    for sql in (f"UPDATE {table} SET {column} = {value}", f"DELETE FROM {table}"):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)
    with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM education_enrolment")


def test_the_profile_is_versioned(world, child):
    r = patch(
        world["educ"], rec(child) + "profile/", {"learning_needs": "Reading support (fictional)"}
    )
    assert r.status_code == 200 and r.json()["version"] == 2
    assert (
        patch(
            world["educ"], rec(child) + "profile/", {"aspirations": "x", "version": 9}
        ).status_code
        == 400
    )
    for event in AuditEvent.objects.filter(event_type="EDUCATION_PROFILE_UPDATED"):
        assert "Reading" not in str(event.metadata)


def test_the_attention_list_finds_unenrolled_school_age_children_and_low_attendance(world, school):
    young = make_child(world, dob=f"{TODAY.year - 8}-01-01", first="Young")
    baby = make_child(world, dob=f"{TODAY.year - 1}-01-01", first="Baby")
    kid = make_child(world, dob=f"{TODAY.year - 10}-01-01", first="Kid")
    items = world["educ"].get(EDU + "attention/").json()["results"]
    names = {i["name"].split()[0]: i["kind"] for i in items}
    assert names.get("Young") == "NOT_ENROLLED" and names.get("Kid") == "NOT_ENROLLED"
    assert "Baby" not in names
    e = enrol(world["educ"], kid, school).json()
    post(
        world["educ"],
        rec(kid) + "attendance/",
        {"enrolment": e["id"], "year": TODAY.year, "term": 1, "days_open": 50, "days_present": 30},
    )
    items = world["educ"].get(EDU + "attention/").json()["results"]
    names = {i["name"].split()[0]: i["kind"] for i in items}
    assert names["Kid"] == "LOW_ATTENDANCE" and names["Young"] == "NOT_ENROLLED"
    assert young and baby


def test_documents_need_education_rights(world, child):
    policy = store.PARENTS["child_education"]
    assert policy.can_view(world["edu"], child["id"]) and policy.can_attach(
        world["edu"], child["id"]
    )
    assert policy.can_view(world["ed"], child["id"]) and not policy.can_attach(
        world["ed"], child["id"]
    )
    for key in ("sw", "med", "lead", "admin", "hr", "fin"):
        assert not policy.can_view(world[key], child["id"])


def test_every_education_table_declares_a_policy_and_child_tables_never_go_offline():
    from django.apps import apps

    for model in apps.get_app_config("education").get_models():
        policy = model.SYNC_POLICY
        assert policy["offline_read"] is False and policy["offline_write"] is False
        if model.__name__ != "School":
            assert policy["classification"] == "CHILD_SENSITIVE"
