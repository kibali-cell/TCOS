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


def exam(world):
    kinds = world["educ"].get(EDU + "assessment-types/").json()["results"]
    return next(k["id"] for k in kinds if k["name"] == "Examination")


BANDS = [
    {"grade": "A", "min_percent": "75", "meaning": "Excellent"},
    {"grade": "B", "min_percent": "60"},
    {"grade": "C", "min_percent": "40"},
    {"grade": "D", "min_percent": "0", "meaning": "Needs support"},
]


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


def test_executive_director_and_welfare_may_read_but_not_write(world, child, school):
    for key in ("edc", "swc"):
        assert world[key].get(rec(child)).status_code == 200
        assert enrol(world[key], child, school).status_code == 403
        assert (
            patch(world[key], rec(child) + "profile/", {"learning_needs": "x"}).status_code == 403
        )
        assert world[key].get(EDU + "attention/").status_code == 200


@pytest.mark.parametrize("key", ["medc", "leadc", "adminc", "hrc", "finc"])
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
        "assessment_type": exam(world),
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
        {
            "enrolment": e["id"],
            "year": TODAY.year,
            "term": 1,
            "assessment_type": exam(world),
            "subject": "Maths",
            "score": "50",
        },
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
    assert policy.can_view(world["sw"], child["id"]) and not policy.can_attach(
        world["sw"], child["id"]
    )
    for key in ("med", "lead", "admin", "hr", "fin"):
        assert not policy.can_view(world[key], child["id"])


def test_every_education_table_declares_a_policy_and_child_tables_never_go_offline():
    from django.apps import apps

    for model in apps.get_app_config("education").get_models():
        policy = model.SYNC_POLICY
        assert policy["offline_read"] is False and policy["offline_write"] is False
        if model.__name__ not in ("School", "AssessmentType", "GradeScale", "GradeBand"):
            assert policy["classification"] == "CHILD_SENSITIVE"


# --- Configurable grading (D-140) -------------------------------------------------------------


def scale(client, bands=BANDS, **extra):
    return post(client, EDU + "grade-scales/", {"name": "Home scale", "bands": bands, **extra})


def adopt(world, bands=BANDS, **extra):
    """Propose a scale as the Education Officer and approve it as the Executive Director."""
    r = scale(world["educ"], bands, **extra)
    assert r.status_code == 201, r.content
    done = post(
        world["edc"], url("requests", r.json()["request_id"], "approve"), {"password": PASSWORD}
    )
    assert done.status_code == 200, done.content
    body = world["educ"].get(EDU + "grade-scales/").json()["results"]
    return next(x for x in body if x["id"] == r.json()["id"])


def result(world, child, enrolment, score, maximum=None, **extra):
    body = {
        "enrolment": enrolment,
        "year": TODAY.year,
        "term": 1,
        "assessment_type": exam(world),
        "subject": "Maths",
        "score": score,
        **extra,
    }
    if maximum is not None:
        body["max_score"] = maximum
    return post(world["educ"], rec(child) + "assessments/", body)


def test_without_a_configured_scale_no_grade_is_invented(world, child, school):
    e = enrol(world["educ"], child, school).json()
    r = result(world, child, e["id"], "80", grade="A")  # a client-supplied grade is ignored
    assert r.status_code == 201 and r.json()["grade"] == "" and r.json()["grade_scale"] is None


def test_the_grade_comes_from_the_homes_scale_and_the_percentage(world, child, school):
    adopt(world)
    e = enrol(world["educ"], child, school).json()
    cases = [
        ("75", None, "A"),
        ("74.9", None, "B"),
        ("60", None, "B"),
        ("0", None, "D"),
        ("15", "20", "A"),
        ("11", "20", "C"),
        ("39", "40", "A"),
    ]
    for score, maximum, expected in cases:
        r = result(world, child, e["id"], score, maximum)
        assert r.status_code == 201, r.content
        assert r.json()["grade"] == expected, (score, maximum)
    shown = result(world, child, e["id"], "15", "20").json()
    assert shown["max_score"] == "20.0" and shown["percent"] == 75.0
    assert shown["assessment_type"] == "Examination" and shown["grade_scale"].endswith("v1")


def test_score_and_maximum_are_validated(world, child, school):
    e = enrol(world["educ"], child, school).json()
    assert result(world, child, e["id"], "21", "20").status_code == 400
    assert result(world, child, e["id"], "5", "0").status_code == 400
    assert result(world, child, e["id"], "5", "5000").status_code == 400
    assert result(world, child, e["id"], "-1").status_code == 400
    bad = post(
        world["educ"],
        rec(child) + "assessments/",
        {
            "enrolment": e["id"],
            "year": TODAY.year,
            "term": 1,
            "subject": "x",
            "score": "5",
            "assessment_type": "00000000-0000-4000-8000-000000000000",
        },
    )
    assert bad.status_code == 400


def test_changing_the_scale_never_rewrites_old_grades(world, child, school):
    adopt(world)
    e = enrol(world["educ"], child, school).json()
    old = result(world, child, e["id"], "70").json()
    assert old["grade"] == "B"
    harder = [
        {"grade": "Distinction", "min_percent": "80"},
        {"grade": "Pass", "min_percent": "50"},
        {"grade": "Fail", "min_percent": "0"},
    ]
    v2 = adopt(world, harder, reason="Ministry changed the scale")
    assert v2["version_number"] == 2 and v2["is_active"]
    new = result(world, child, e["id"], "70").json()
    assert new["grade"] == "Pass" and new["grade_scale"].endswith("v2")
    shown = {a["id"]: a for a in world["educ"].get(rec(child)).json()["assessments"]}
    assert shown[old["id"]]["grade"] == "B" and shown[old["id"]]["grade_scale"].endswith("v1")
    scales = world["educ"].get(EDU + "grade-scales/").json()["results"]
    assert [x["version_number"] for x in scales] == [2, 1]
    assert [x["is_active"] for x in scales] == [True, False]
    assert len(scales[1]["bands"]) == 4  # the old scale is preserved intact


def test_scale_rules(world):
    ed = world["educ"]
    assert (
        scale(
            ed, [{"grade": "A", "min_percent": "50"}, {"grade": "B", "min_percent": "10"}]
        ).status_code
        == 400
    )  # not from 0
    assert scale(ed, [{"grade": "A", "min_percent": "0"}]).status_code == 400  # too few
    assert (
        scale(
            ed, [{"grade": "A", "min_percent": "0"}, {"grade": "a", "min_percent": "50"}]
        ).status_code
        == 400
    )
    assert (
        scale(
            ed, [{"grade": "A", "min_percent": "0"}, {"grade": "B", "min_percent": "0"}]
        ).status_code
        == 400
    )
    adopt(world)
    assert scale(ed).status_code == 400  # a later version needs a reason


def test_only_education_editors_change_the_scale(world):
    adopt(world)
    for key in ("swc", "edc", "medc", "adminc"):
        assert scale(world[key], reason="x").status_code in (403, 404)
    assert world["swc"].get(EDU + "grade-scales/").status_code == 200  # read-only for welfare


def test_scales_and_bands_are_protected_in_the_database(world):
    adopt(world)
    for sql in (
        "UPDATE education_gradeband SET grade = 'Z'",
        "DELETE FROM education_gradeband",
        "DELETE FROM education_gradescale",
    ):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(sql)


def test_assessment_types_are_configurable_and_start_with_three(world):
    names = [k["name"] for k in world["educ"].get(EDU + "assessment-types/").json()["results"]]
    assert names == ["Assignment", "Examination", "Test"]
    assert post(world["educ"], EDU + "assessment-types/", {"name": "Practical"}).status_code == 201
    assert post(world["educ"], EDU + "assessment-types/", {"name": "test"}).status_code == 400
    assert post(world["swc"], EDU + "assessment-types/", {"name": "X"}).status_code == 403
    assert AuditEvent.objects.filter(event_type="EDUCATION_GRADE_SCALE_CHANGED").count() == 0
    scale(world["educ"])
    event = AuditEvent.objects.filter(event_type="EDUCATION_GRADE_SCALE_CHANGED").get()
    assert event.metadata["version"] == 1


# --- Grading scale approval (D-149) -----------------------------------------------------------


def test_a_proposed_scale_is_inactive_until_the_executive_director_approves(world, child, school):
    r = scale(world["educ"])
    assert r.status_code == 201 and r.json()["state"] == "PROPOSED" and not r.json()["is_active"]
    e = enrol(world["educ"], child, school).json()
    assert result(world, child, e["id"], "75").json()["grade"] == ""  # nothing active yet
    own = post(
        world["educ"], url("requests", r.json()["request_id"], "approve"), {"password": PASSWORD}
    )
    assert own.status_code in (400, 403, 404)  # nobody approves their own proposal
    assert (
        post(
            world["edc"], url("requests", r.json()["request_id"], "approve"), {"password": PASSWORD}
        ).status_code
        == 200
    )
    assert result(world, child, e["id"], "75").json()["grade"] == "A"


def test_a_rejected_scale_never_becomes_active(world, child, school):
    adopt(world)
    r = scale(
        world["educ"],
        [{"grade": "X", "min_percent": "0"}, {"grade": "Y", "min_percent": "50"}],
        reason="try",
    )
    assert r.status_code == 201
    done = post(
        world["edc"],
        url("requests", r.json()["request_id"], "reject"),
        {"comment": "No", "password": PASSWORD},
    )
    assert done.status_code == 200, done.content
    rows = world["educ"].get(EDU + "grade-scales/").json()["results"]
    assert [x["state"] for x in rows] == ["REJECTED", "ACTIVE"]
    e = enrol(world["educ"], child, school).json()
    assert result(world, child, e["id"], "80").json()["grade"] == "A"  # still the old scale
    assert scale(world["educ"], reason="again").status_code == 201  # a new proposal is allowed


def test_only_one_scale_proposal_may_be_open(world):
    assert scale(world["educ"]).status_code == 201
    assert scale(world["educ"], reason="second").status_code == 400
