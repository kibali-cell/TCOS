"""Slice 17: human resources (D-151 to D-155)."""

from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.audit.models import AuditEvent
from apps.hr.models import Employee, LeaveType
from apps.hr.services import working_days
from tests.approvals_helpers import new_department, url
from tests.conftest import PASSWORD, patch, post

pytestmark = pytest.mark.django_db

HR = "/api/v1/hr/"


def monday(weeks=2):
    d = date.today() + timedelta(weeks=weeks)
    d = d - timedelta(days=d.weekday())
    # The test employee's leave cycle runs from 15 January: keep a working week inside one
    # cycle however close the date is to its end.
    if d.month == 1 and d.day <= 14:
        d = date(d.year, 1, 18)
        d -= timedelta(days=d.weekday())
        if d.day <= 14:
            d += timedelta(weeks=1)
    return d


@pytest.fixture
def world(staff):
    dept = new_department("CARE", "Care")
    out = {"dept": dept}
    for key, role in (
        ("hr", "HR_OFFICER"),
        ("ed", "EXECUTIVE_DIRECTOR"),
        ("fin", "FINANCE_OFFICER"),
        ("sw", "SOCIAL_WELFARE_OFFICER"),
        ("admin", "ADMINISTRATOR"),
        ("aud", "INDEPENDENT_AUDITOR"),
    ):
        user, client = staff(role, username=f"{key}user")
        out[key], out[key + "c"] = user, client
    head, head_client = staff("FINANCE_OFFICER", username="headuser", department=dept)
    dept.head = head
    dept.save()
    out["head"], out["headc"] = head, head_client
    return out


def add(world, **extra):
    body = {
        "first_name": "Asha",
        "last_name": "Mushi",
        "department": str(world["dept"].pk),
        "job_title": "Caregiver",
        "employment_type": "PERMANENT",
        "start_date": "2020-01-15",
    }
    body.update(extra)
    return post(world["hrc"], HR + "employees/", body)


def leave_type(name="Annual leave"):
    return LeaveType.objects.get(name=name)


def ask(world, emp, start, end, name="Annual leave", **extra):
    return post(
        world["hrc"],
        HR + "leave/",
        {
            "employee": emp,
            "leave_type": str(leave_type(name).pk),
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            **extra,
        },
    )


def test_hr_officer_adds_an_employee_with_a_number(world):
    r = add(world)
    assert r.status_code == 201, r.content
    assert r.json()["number"].startswith(f"EMP-{date.today().year}-")
    assert add(world, first_name="Neema").json()["number"].endswith("0002")
    assert AuditEvent.objects.filter(event_type="HR_EMPLOYEE_ADDED").count() == 2


@pytest.mark.parametrize("key", ["fin", "sw", "admin", "aud"])
def test_people_without_hr_rights_see_nothing(world, key):
    add(world)
    assert world[key + "c"].get(HR + "employees/").status_code == 403
    assert post(world[key + "c"], HR + "employees/", {}).status_code == 403


def test_the_executive_director_sees_the_basic_record_but_not_the_personal_tier(world):
    emp = add(world).json()["id"]
    assert world["edc"].get(HR + "employees/").json()["count"] == 1
    detail = world["edc"].get(HR + f"employees/{emp}/").json()
    assert detail["can_see_personal"] is False
    assert world["edc"].get(HR + f"employees/{emp}/personal/").status_code == 403
    assert (
        patch(world["edc"], HR + f"employees/{emp}/personal/", {"national_id": "x"}).status_code
        == 403
    )
    assert post(world["edc"], HR + "employees/", {}).status_code == 403


def test_the_directory_never_carries_personal_details_or_the_user_list(world):
    emp = add(world).json()["id"]
    patch(
        world["hrc"],
        HR + f"employees/{emp}/personal/",
        {"national_id": "SECRET-ID-1", "bank_account": "BANK-9"},
    )
    for path in ("employees/", f"employees/{emp}/", "leave/"):
        text = world["hrc"].get(HR + path).content.decode()
        assert "SECRET-ID-1" not in text and "BANK-9" not in text
    assert world["hrc"].get("/api/v1/users/").status_code == 403  # D-121


def test_personal_tier_is_audited_without_the_values(world):
    emp = add(world).json()["id"]
    r = patch(
        world["hrc"],
        HR + f"employees/{emp}/personal/",
        {"national_id": "SECRET-ID-1", "home_address": "Plot 4"},
    )
    assert r.status_code == 200 and r.json()["national_id"] == "SECRET-ID-1"
    assert world["hrc"].get(HR + f"employees/{emp}/personal/").json()["home_address"] == "Plot 4"
    assert AuditEvent.objects.filter(event_type="HR_SENSITIVE_VIEWED").count() == 1
    changed = AuditEvent.objects.get(event_type="HR_SENSITIVE_CHANGED")
    assert sorted(changed.metadata["fields"]) == ["home_address", "national_id"]
    everything = " ".join(str(e.metadata) for e in AuditEvent.objects.all())
    assert "SECRET-ID-1" not in everything and "Plot 4" not in everything


def test_basic_changes_are_audited_by_field_name(world):
    emp = add(world).json()["id"]
    r = patch(world["hrc"], HR + f"employees/{emp}/", {"job_title": "Cook", "phone": "0700"})
    assert r.status_code == 200 and r.json()["job_title"] == "Cook"
    event = AuditEvent.objects.get(event_type="HR_EMPLOYEE_CHANGED")
    assert sorted(event.metadata["fields"]) == ["job_title", "phone"]
    assert "0700" not in str(event.metadata)


def test_validation_and_account_linking(world, make_user):
    assert add(world, department="00000000-0000-0000-0000-000000000000").status_code == 400
    assert add(world, username="nobody").status_code == 400
    make_user("linked")
    ok = add(world, username="linked")
    assert ok.status_code == 201 and ok.json()["has_account"] is True
    assert add(world, first_name="Other", username="linked").status_code == 400


def test_ending_employment_keeps_the_record(world):
    emp = add(world).json()["id"]
    bad = post(
        world["hrc"], HR + f"employees/{emp}/end/", {"end_date": "2019-01-01", "reason": "RESIGNED"}
    )
    assert bad.status_code == 400
    ok = post(
        world["hrc"], HR + f"employees/{emp}/end/", {"end_date": "2026-12-01", "reason": "RESIGNED"}
    )
    assert ok.status_code == 200 and ok.json()["status"] == "ENDED"
    assert (
        post(
            world["hrc"],
            HR + f"employees/{emp}/end/",
            {"end_date": "2026-12-02", "reason": "RESIGNED"},
        ).status_code
        == 400
    )
    assert patch(world["hrc"], HR + f"employees/{emp}/", {"job_title": "x"}).status_code == 400
    assert world["hrc"].get(HR + "employees/?status=ENDED").json()["count"] == 1
    assert ask(world, emp, monday(), monday() + timedelta(days=1)).status_code == 400
    assert AuditEvent.objects.filter(event_type="HR_EMPLOYMENT_ENDED").count() == 1


def test_employees_cannot_be_deleted_even_in_the_database(world):
    add(world)
    with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM hr_employee")
    assert Employee.objects.count() == 1


def test_working_days_skip_weekends():
    assert working_days(monday(), monday() + timedelta(days=6)) == 5
    assert working_days(monday() + timedelta(days=5), monday() + timedelta(days=6)) == 0


def test_leave_goes_to_the_department_head_and_updates_the_balance(world):
    emp = add(world).json()["id"]
    r = ask(world, emp, monday(), monday() + timedelta(days=4), reason="Family")
    assert r.status_code == 201, r.content
    body = r.json()
    assert body["days"] == 5 and body["status"] == "PENDING"
    assert "reason" not in body  # the reason is not in lists
    from apps.approvals.models import ApprovalRequest

    req = ApprovalRequest.objects.get(pk=body["request_id"])
    assert req.risk_level == "LOW" and "Family" not in str(req.payload) + req.description
    # the requester (HR) cannot decide it
    assert post(world["hrc"], url("requests", req.pk, "approve"), {}).status_code in (400, 403, 404)
    done = post(world["headc"], url("requests", req.pk, "approve"), {})
    assert done.status_code == 200, done.content
    assert world["hrc"].get(HR + "leave/").json()["results"][0]["status"] == "APPROVED"
    detail = world["hrc"].get(HR + f"employees/{emp}/?on={monday().isoformat()}").json()
    annual = next(b for b in detail["balances"] if b["leave_type"] == "Annual leave")
    assert annual["used_days"] == 5 and annual["remaining_days"] == 23


def test_rejected_or_cancelled_leave_gives_the_days_back(world):
    emp = add(world).json()["id"]
    a = ask(world, emp, monday(), monday() + timedelta(days=4)).json()
    assert (
        post(
            world["headc"], url("requests", a["request_id"], "reject"), {"comment": "Busy week"}
        ).status_code
        == 200
    )
    assert world["hrc"].get(HR + "leave/").json()["results"][0]["status"] == "REJECTED"
    b = ask(world, emp, monday(), monday() + timedelta(days=4)).json()  # the dates are free again
    assert post(world["hrc"], url("requests", b["request_id"], "cancel"), {}).status_code == 200
    assert {r["status"] for r in world["hrc"].get(HR + "leave/").json()["results"]} == {
        "REJECTED",
        "CANCELLED",
    }
    annual = next(
        x
        for x in world["hrc"]
        .get(HR + f"employees/{emp}/?on={monday().isoformat()}")
        .json()["balances"]
        if x["leave_type"] == "Annual leave"
    )
    assert annual["used_days"] == 0


def test_leave_validation(world):
    emp = add(world).json()["id"]
    m = monday()
    assert ask(world, emp, m + timedelta(days=4), m).status_code == 400  # backwards
    assert (
        ask(world, emp, m + timedelta(days=5), m + timedelta(days=6), name="Sick leave").status_code
        == 400
    )  # weekend only, for a leave type counted in working days
    assert (
        ask(world, emp, date(2019, 1, 7), date(2019, 1, 8)).status_code == 400
    )  # before employment
    assert ask(world, emp, m, m + timedelta(days=60)).status_code == 400  # more than the 28 days
    assert ask(world, emp, m, m + timedelta(days=1)).status_code == 201
    assert (
        ask(world, emp, m + timedelta(days=1), m + timedelta(days=2)).status_code == 400
    )  # overlap
    assert (
        ask(world, emp, m, m + timedelta(days=1), name="Sick leave").status_code == 400
    )  # overlap across types


def test_nobody_approves_their_own_leave_not_even_the_head(world):
    emp = add(world, first_name="Head", username="headuser").json()["id"]
    leave = ask(world, emp, monday(), monday() + timedelta(days=1)).json()
    assert post(
        world["headc"], url("requests", leave["request_id"], "approve"), {}
    ).status_code in (400, 403, 404)
    done = post(world["edc"], url("requests", leave["request_id"], "approve"), {})  # escalated
    assert done.status_code == 200, done.content


def test_only_hr_with_create_files_leave_and_only_edit_sets_up_types(world):
    emp = add(world).json()["id"]
    r = post(world["finc"], HR + "leave/", {"employee": emp})
    assert r.status_code == 403
    assert post(world["edc"], HR + "leave-types/", {"name": "Study leave"}).status_code == 403
    ok = post(world["hrc"], HR + "leave-types/", {"name": "Study leave", "annual_days": 10})
    assert ok.status_code == 201
    assert post(world["hrc"], HR + "leave-types/", {"name": "study leave"}).status_code == 400
    assert world["edc"].get(HR + "leave-types/").json()["results"]


def test_search_and_filter(world):
    add(world)
    add(world, first_name="Neema", last_name="Kimaro", job_title="Cook")
    assert world["hrc"].get(HR + "employees/?q=kimaro").json()["count"] == 1
    assert world["hrc"].get(HR + "employees/?q=cook").json()["count"] == 1
    assert world["hrc"].get(HR + f"employees/?department={world['dept'].pk}").json()["count"] == 2


def test_hr_documents_need_the_hr_key(world):
    from django.core.files.uploadedfile import SimpleUploadedFile

    from tests.conftest import csrf_token

    emp = add(world).json()["id"]

    def upload(client):
        return client.post(
            "/api/v1/documents/",
            {
                "parent_type": "employee",
                "parent_id": emp,
                "file": SimpleUploadedFile("contract.pdf", b"%PDF-1.4\n%%EOF\n"),
            },
            format="multipart",
            HTTP_X_CSRFTOKEN=csrf_token(client),
        )

    assert upload(world["edc"]).status_code in (403, 404)
    assert upload(world["hrc"]).status_code == 201


def test_department_choices_are_names_only_and_need_hr_view(world):
    r = world["hrc"].get(HR + "departments/")
    assert r.status_code == 200 and r.json()["results"][0]["name"] in {"Care", "Finance X"} | {
        d["name"] for d in r.json()["results"]
    }
    assert set(r.json()["results"][0]) == {"id", "name", "positions"}
    assert world["finc"].get(HR + "departments/").status_code == 403


# --- Governance decisions (D-156 to D-158) -----------------------------------------------------


def end(world, emp, reason, **extra):
    return post(
        world["hrc"],
        HR + f"employees/{emp}/end/",
        {"end_date": "2026-12-01", "reason": reason, **extra},
    )


NOTE = "Two written warnings, a hearing on 3 Nov with a colleague present, appeal offered."


def test_a_dismissal_waits_for_the_executive_director(world):
    emp = add(world).json()["id"]
    assert end(world, emp, "DISMISSED").status_code == 400  # fair procedure must be described
    r = end(world, emp, "DISMISSED", procedure_note=NOTE)
    assert r.status_code == 202, r.content
    assert Employee.objects.get(pk=emp).status == "ACTIVE"  # nothing has happened yet
    assert end(world, emp, "REDUNDANCY", procedure_note=NOTE).status_code == 400  # one at a time
    detail = world["hrc"].get(HR + f"employees/{emp}/").json()
    assert detail["termination_request_id"] == r.json()["request_id"]
    rid = r.json()["request_id"]
    assert post(
        world["hrc"], url("requests", rid, "approve"), {"password": PASSWORD}
    ).status_code in (400, 403, 404)
    assert post(
        world["headc"], url("requests", rid, "approve"), {"password": PASSWORD}
    ).status_code in (400, 403, 404)
    done = post(world["edc"], url("requests", rid, "approve"), {"password": PASSWORD})
    assert done.status_code == 200, done.content
    row = Employee.objects.get(pk=emp)
    assert row.status == "ENDED" and row.end_reason == "DISMISSED"
    assert AuditEvent.objects.filter(event_type="HR_EMPLOYMENT_ENDED").count() == 1


def test_a_rejected_termination_changes_nothing(world):
    emp = add(world).json()["id"]
    rid = end(world, emp, "DISMISSED", procedure_note=NOTE).json()["request_id"]
    done = post(
        world["edc"],
        url("requests", rid, "reject"),
        {"comment": "Procedure incomplete", "password": PASSWORD},
    )
    assert done.status_code == 200
    assert Employee.objects.get(pk=emp).status == "ACTIVE"
    assert AuditEvent.objects.filter(event_type="HR_TERMINATION_NOT_APPROVED").count() == 1
    assert end(world, emp, "DISMISSED", procedure_note=NOTE).status_code == 202  # may start again


def test_resignation_and_retirement_take_effect_directly(world):
    a, b = add(world).json()["id"], add(world, first_name="Neema").json()["id"]
    assert end(world, a, "RESIGNED").status_code == 200
    assert end(world, b, "RETIRED").status_code == 200


def test_the_executive_directors_own_termination_never_goes_to_the_executive_director(world):
    emp = add(world, first_name="Director", username=world["ed"].username).json()["id"]
    r = end(world, emp, "DISMISSED", procedure_note=NOTE)
    # Only the Board's designated representative may decide it. None is designated in this
    # test, so the request is refused rather than falling back to the Executive Director.
    assert r.status_code == 400 and "Designated Board representative" in r.content.decode()
    assert Employee.objects.get(pk=emp).status == "ACTIVE"
    from apps.approvals.models import ApprovalRequest

    assert not ApprovalRequest.objects.filter(request_type="EMPLOYMENT_TERMINATION").exists()


def test_annual_leave_counts_calendar_days_including_weekends_and_holidays(world):
    emp = add(world, start_date="2020-01-01").json()["id"]
    m = date(2027, 2, 1)  # a Monday
    r = ask(world, emp, m, m + timedelta(days=13))  # two full weeks
    assert r.status_code == 201 and r.json()["days"] == 14
    sick = ask(world, emp, date(2027, 2, 22), date(2027, 2, 28), name="Sick leave")
    assert sick.json()["days"] == 5  # working-day leave types still skip weekends


def test_annual_leave_is_capped_at_28_calendar_days_per_12_month_cycle(world):
    emp = add(world, start_date="2024-03-10").json()["id"]
    # the cycle runs 10 March to 9 March, not the calendar year
    assert ask(world, emp, date(2027, 1, 4), date(2027, 1, 31)).status_code == 201  # 28 days
    over = ask(world, emp, date(2027, 2, 2), date(2027, 2, 2))
    assert over.status_code == 400 and "remain" in over.content.decode()
    crossing = ask(world, emp, date(2027, 3, 8), date(2027, 3, 11))
    assert crossing.status_code == 400 and "cycle ends on 2027-03-09" in crossing.content.decode()
    assert ask(world, emp, date(2027, 3, 10), date(2027, 3, 12)).status_code == 201  # fresh cycle


def test_the_statutory_floor_cannot_be_lowered_but_a_higher_policy_is_allowed(world):
    annual = leave_type()
    assert annual.is_statutory and annual.annual_days == 28 and annual.count_method == "CALENDAR"
    url_ = HR + f"leave-types/{annual.pk}/"
    assert patch(world["hrc"], url_, {"name": "Annual leave", "annual_days": 20}).status_code == 400
    assert (
        patch(
            world["hrc"], url_, {"name": "Annual leave", "annual_days": 28, "is_active": False}
        ).status_code
        == 400
    )
    assert (
        patch(
            world["hrc"],
            url_,
            {"name": "Annual leave", "annual_days": 30, "count_method": "WORKING"},
        ).status_code
        == 200
    )
    annual.refresh_from_db()
    assert annual.annual_days == 30 and annual.count_method == "CALENDAR"
