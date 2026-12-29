# ruff: noqa: F811
"""Slice 20: projects (D-180 to D-183)."""

from datetime import date, timedelta

import pytest
from django.db import connection, transaction
from django.db.utils import InternalError, ProgrammingError

from apps.audit.models import AuditEvent
from tests.approvals_helpers import url
from tests.conftest import PASSWORD, patch, post
from tests.test_slice16 import FIN, approve, bank, pay, world  # noqa: F401

pytestmark = pytest.mark.django_db
PJ = "/api/v1/projects/"
TODAY = date.today()


@pytest.fixture
def pw(world, staff):
    user, client = staff("PROJECT_MANAGER", username="pmuser")
    world["pm"], world["pmc"] = user, client
    return world


def project(world, **extra):
    body = {
        "title": "Borehole for the compound",
        "objective": "Provide a reliable clean water supply for the Home",
        "planned_start": TODAY.isoformat(),
        "planned_end": (TODAY + timedelta(days=120)).isoformat(),
        "budget_tzs": 2_000_000,
        "beneficiary_estimate": 85,
    }
    r = post(world["pmc"], PJ + "projects/", body | extra)
    assert r.status_code == 201, r.content
    return r.json()


def milestone(world, p, title="Drilling done", days=30):
    r = post(
        world["pmc"],
        PJ + "milestones/",
        {
            "project": p["id"],
            "title": title,
            "due_date": (TODAY + timedelta(days=days)).isoformat(),
        },
    )
    assert r.status_code == 201, r.content
    return r.json()


def decide(world, request_id, action="approve", who="edc"):
    body = {"password": PASSWORD} | ({"comment": "Not now"} if action == "reject" else {})
    return post(world[who], url("requests", request_id, action), body)


def active(world, **extra):
    p = project(world, **extra)
    milestone(world, p)
    rid = post(world["pmc"], PJ + f"projects/{p['id']}/start/", {}).json()["request_id"]
    assert decide(world, rid).status_code == 200
    return world["pmc"].get(PJ + f"projects/{p['id']}/").json()


def get(world, p):
    return world["pmc"].get(PJ + f"projects/{p['id']}/").json()


# --- Access -----------------------------------------------------------------------------------


def test_only_the_project_manager_writes_and_others_view_or_are_refused(pw):
    project(pw)
    for key in ("edc", "boardc"):
        assert pw[key].get(PJ + "projects/").status_code == 200
        assert post(pw[key], PJ + "projects/", {}).status_code == 403
    for key in ("finc", "swc", "educ", "medc", "hrc"):
        assert pw[key].get(PJ + "projects/").status_code == 403


def test_project_text_is_validated_and_kept_out_of_the_audit_log(pw):
    bad = post(
        pw["pmc"],
        PJ + "projects/",
        {
            "title": "X",
            "objective": "Too short",
            "planned_start": TODAY.isoformat(),
            "planned_end": TODAY.isoformat(),
        },
    )
    assert bad.status_code == 400
    back = post(
        pw["pmc"],
        PJ + "projects/",
        {
            "title": "X",
            "objective": "A long enough objective",
            "planned_start": TODAY.isoformat(),
            "planned_end": (TODAY - timedelta(days=1)).isoformat(),
        },
    )
    assert back.status_code == 400
    p = project(pw, title="Secret Wing Plan")
    text = " ".join(str(e.metadata) for e in AuditEvent.objects.filter(event_type="PROJECT_ADDED"))
    assert "Secret Wing" not in text and p["number"] in text


# --- Start and closure are decided by the Executive Director ------------------------------------


def test_a_project_starts_only_when_the_executive_director_approves(pw):
    p = project(pw)
    assert post(pw["pmc"], PJ + f"projects/{p['id']}/start/", {}).status_code == 400  # no milestone
    milestone(pw, p)
    r = post(pw["pmc"], PJ + f"projects/{p['id']}/start/", {})
    assert r.status_code == 201, r.content
    rid = r.json()["request_id"]
    assert get(pw, p)["status"] == "PLANNED"
    assert post(pw["pmc"], PJ + f"projects/{p['id']}/start/", {}).status_code == 400  # already open
    assert decide(pw, rid, who="boardc").status_code in (400, 403, 404)
    assert decide(pw, rid).status_code == 200
    done = get(pw, p)
    assert done["status"] == "ACTIVE" and done["actual_start"] == TODAY.isoformat()
    assert AuditEvent.objects.filter(event_type="PROJECT_STARTED").exists()


def test_a_refused_start_leaves_the_project_planned_and_can_be_asked_again(pw):
    p = project(pw)
    milestone(pw, p)
    rid = post(pw["pmc"], PJ + f"projects/{p['id']}/start/", {}).json()["request_id"]
    assert decide(pw, rid, "reject").status_code == 200
    assert get(pw, p)["status"] == "PLANNED"
    assert post(pw["pmc"], PJ + f"projects/{p['id']}/start/", {}).status_code == 201


def test_closing_needs_finished_milestones_a_note_and_the_executive_directors_approval(pw):
    p = active(pw)
    ask = {"outcome": "COMPLETED", "note": "Short"}
    assert post(pw["pmc"], PJ + f"projects/{p['id']}/close/", ask).status_code == 400
    ask["note"] = "Borehole drilled, tested and handed over to the Home"
    r = post(pw["pmc"], PJ + f"projects/{p['id']}/close/", ask)
    assert r.status_code == 400  # a milestone is still pending
    ms = get(pw, p)["milestones"][0]
    assert (
        post(pw["pmc"], PJ + f"milestones/{ms['id']}/", {"action": "complete"}).status_code == 200
    )
    r = post(pw["pmc"], PJ + f"projects/{p['id']}/close/", ask)
    assert r.status_code == 201, r.content
    assert decide(pw, r.json()["request_id"]).status_code == 200
    done = get(pw, p)
    assert done["status"] == "COMPLETED" and done["closed_on"] == TODAY.isoformat()
    # a closed project is final
    assert patch(pw["pmc"], PJ + f"projects/{p['id']}/", {"title": "New"}).status_code == 400
    assert (
        post(pw["pmc"], PJ + "notes/", {"project": p["id"], "text": "Late note here"}).status_code
        == 400
    )
    assert milestone_status(pw, p, "Late", 5) == 400


def milestone_status(world, p, title, days):
    return post(
        world["pmc"],
        PJ + "milestones/",
        {
            "project": p["id"],
            "title": title,
            "due_date": (TODAY + timedelta(days=days)).isoformat(),
        },
    ).status_code


def test_a_running_project_can_be_ended_early_with_a_documented_reason(pw):
    p = active(pw)
    r = post(
        pw["pmc"],
        PJ + f"projects/{p['id']}/close/",
        {"outcome": "TERMINATED", "note": "Funding withdrawn by the donor; work stopped"},
    )
    assert r.status_code == 201
    assert decide(pw, r.json()["request_id"]).status_code == 200
    assert get(pw, p)["status"] == "TERMINATED"


def test_a_planned_project_can_be_cancelled_with_a_reason_but_a_started_one_cannot(pw):
    p = project(pw)
    assert post(pw["pmc"], PJ + f"projects/{p['id']}/cancel/", {"reason": "no"}).status_code == 400
    ok = post(pw["pmc"], PJ + f"projects/{p['id']}/cancel/", {"reason": "Plan replaced by another"})
    assert ok.status_code == 200 and ok.json()["status"] == "CANCELLED"
    run = active(pw)
    assert (
        post(
            pw["pmc"], PJ + f"projects/{run['id']}/cancel/", {"reason": "Change of mind"}
        ).status_code
        == 400
    )


# --- Milestones, notes, hold --------------------------------------------------------------------


def test_milestones_complete_only_while_active_and_dropping_needs_a_reason(pw):
    p = project(pw)
    m = milestone(pw, p)
    assert post(pw["pmc"], PJ + f"milestones/{m['id']}/", {"action": "complete"}).status_code == 400
    assert post(pw["pmc"], PJ + f"milestones/{m['id']}/", {"action": "drop"}).status_code == 400
    ok = post(pw["pmc"], PJ + f"milestones/{m['id']}/", {"action": "drop", "note": "Scope"})
    assert ok.status_code == 400  # note under 10 characters
    ok = post(
        pw["pmc"],
        PJ + f"milestones/{m['id']}/",
        {"action": "drop", "note": "Scope removed from the plan"},
    )
    assert ok.status_code == 200 and ok.json()["status"] == "DROPPED"
    assert post(pw["pmc"], PJ + f"milestones/{m['id']}/", {"action": "complete"}).status_code == 400


def test_overdue_milestones_are_flagged_and_counted(pw):
    p = active(pw)
    milestone(pw, p, "Late one", days=-3)
    row = next(m for m in get(pw, p)["milestones"] if m["title"] == "Late one")
    assert row["overdue"] is True
    assert pw["pmc"].get(PJ + "summary/").json()["overdue_milestones"] == 1


def test_hold_and_resume_leave_a_note_and_the_progress_log_cannot_be_changed(pw):
    p = active(pw)
    assert post(pw["pmc"], PJ + f"projects/{p['id']}/hold/", {"reason": "rain"}).status_code == 400
    assert (
        post(
            pw["pmc"], PJ + f"projects/{p['id']}/hold/", {"reason": "Rainy season stops work"}
        ).status_code
        == 200
    )
    assert get(pw, p)["status"] == "ON_HOLD"
    assert (
        post(
            pw["pmc"], PJ + f"projects/{p['id']}/resume/", {"reason": "Dry weather returned"}
        ).status_code
        == 200
    )
    note = post(
        pw["pmc"],
        PJ + "notes/",
        {"project": p["id"], "text": "Drilling reached 40 metres", "percent_complete": 60},
    )
    assert note.status_code == 201
    detail = get(pw, p)
    assert len(detail["notes"]) == 3 and detail["percent_complete"] == 60
    assert (
        post(
            pw["pmc"], PJ + "notes/", {"project": p["id"], "text": "Over", "percent_complete": 101}
        ).status_code
        == 400
    )
    for sql in (
        "UPDATE projects_progressnote SET text = 'x'",
        "DELETE FROM projects_progressnote",
        "DELETE FROM projects_project",
    ):
        with pytest.raises((InternalError, ProgrammingError)), transaction.atomic():
            with connection.cursor() as cur:
                cur.execute(sql)


# --- Finance link (D-182) -----------------------------------------------------------------------


def test_expenses_can_be_charged_to_a_running_project_and_reversals_net_off(pw, bank):
    p = active(pw)
    r = pay(pw, bank, 300_000, project=p["id"])
    assert r.status_code == 201, r.content
    assert get(pw, p)["spent_tzs"] == 0  # not counted until approved and posted
    assert approve(pw, r.json()["request_id"]).status_code == 200
    detail = get(pw, p)
    assert detail["spent_tzs"] == 300_000 and detail["budget_tzs"] == 2_000_000
    entry = pw["finc"].get(FIN + "entries/").json()["results"][0]
    assert entry["project"] == p["id"]
    rev = post(
        pw["finc"], f"{FIN}entries/{entry['id']}/reverse/", {"reason": "Paid twice by mistake"}
    )
    assert approve(pw, rev.json()["request_id"]).status_code == 200
    assert get(pw, p)["spent_tzs"] == 0


def test_spending_is_not_blocked_at_the_budget_and_this_is_stated(pw, bank):
    p = active(pw, budget_tzs=100_000)
    r = pay(pw, bank, 400_000, project=p["id"])
    assert r.status_code == 201
    assert "not blocked" in pw["pmc"].get(PJ + "summary/").json()["note"]


def test_a_planned_closed_or_unknown_project_cannot_be_charged(pw, bank):
    planned = project(pw)
    assert pay(pw, bank, 10_000, project=planned["id"]).status_code == 400
    assert pay(pw, bank, 10_000, project="00000000-0000-0000-0000-000000000000").status_code == 400
    run = active(pw)
    r = post(
        pw["pmc"],
        PJ + f"projects/{run['id']}/close/",
        {"outcome": "TERMINATED", "note": "Stopped because the plan changed"},
    )
    decide(pw, r.json()["request_id"])
    assert pay(pw, bank, 10_000, project=run["id"]).status_code == 400


def test_the_dashboard_counts_live_active_projects(pw):
    active(pw)
    figs = {f["key"]: f for f in pw["edc"].get("/api/v1/dashboard/").json()["figures"]}
    assert figs["active_projects"]["value"] == 1
    assert figs["active_projects"]["source"] == "live"
