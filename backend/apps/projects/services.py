"""Project management. Audit entries carry project numbers and amounts only."""

from datetime import date

from django.db import transaction
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.approvals import services as approvals
from apps.approvals.models import OPEN_STATUSES, PROJECT_CLOSURE, PROJECT_START
from apps.audit import events
from apps.audit.service import record as audit
from apps.rbac.permissions import can

from .models import Milestone, ProgressNote, Project, ProjectsSequence

FINAL = ("COMPLETED", "TERMINATED", "CANCELLED")


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _need(user, action):
    if not can(user, "projects", action):
        raise PermissionDenied("You do not have permission to do this.")


def _log(event, actor, object_type, object_id, **meta):
    audit(event, actor=actor, object_type=object_type, object_id=object_id, metadata=meta)


def _text(value, field, maximum, required=False, minimum=0):
    value = (value or "").strip()
    if required and not value:
        _invalid(field, "This is required.")
    if minimum and len(value) < minimum:
        _invalid(field, f"Write at least {minimum} characters.")
    return value[:maximum]


def _number():
    key = f"PRJ-{timezone.now().year}"
    ProjectsSequence.objects.bulk_create([ProjectsSequence(key=key)], ignore_conflicts=True)
    row = ProjectsSequence.objects.select_for_update().get(key=key)
    row.last_value += 1
    row.save(update_fields=["last_value"])
    return f"{key}-{row.last_value:03d}"


def _locked(pk) -> Project:
    project = Project.objects.select_for_update().filter(pk=pk).first()
    if project is None:
        _invalid("project", "Choose a project.")
    return project


def _not_final(project):
    if project.status in FINAL:
        _invalid("project", "This project is closed and can no longer be changed.")


def projects_queryset(params):
    qs = Project.objects.select_related("manager", "department")
    if params.get("status"):
        qs = qs.filter(status=params["status"])
    if q := (params.get("q") or "").strip():
        qs = qs.filter(Q(title__icontains=q) | Q(number__icontains=q))
    return qs


def spent_tzs(project) -> int:
    """Expenses tagged to the project, net of reversals (money recorded in Finance)."""
    from apps.finance.models import LedgerEntry

    rows = LedgerEntry.objects.filter(project=project.pk, kind="EXPENSE")
    spent = rows.filter(reverses__isnull=True).aggregate(t=Coalesce(Sum("amount_tzs"), 0))["t"]
    back = rows.filter(reverses__isnull=False).aggregate(t=Coalesce(Sum("amount_tzs"), 0))["t"]
    return spent - back


def check_taggable(project_id):
    """Called by Finance when a payment names a project (D-182)."""
    project = Project.objects.filter(pk=project_id).first()
    if project is None:
        _invalid("project", "That project does not exist.")
    if project.status not in ("ACTIVE", "ON_HOLD"):
        _invalid(
            "project",
            f"{project.number} is {project.get_status_display().lower()}; "
            "only a running project can be charged.",
        )
    return project


def _dates(start, end):
    if end < start:
        _invalid("planned_end", "The end date cannot be before the start date.")


@transaction.atomic
def add_project(actor, data) -> Project:
    _need(actor, "CREATE")
    _dates(data["planned_start"], data["planned_end"])
    department = None
    if data.get("department"):
        from apps.organisation.models import Department

        department = Department.objects.filter(pk=data["department"]).first()
        if department is None:
            _invalid("department", "Choose a department.")
    project = Project.objects.create(
        number=_number(),
        title=_text(data["title"], "title", 160, required=True),
        objective=_text(data["objective"], "objective", 1000, required=True, minimum=10),
        department=department,
        manager=actor,
        planned_start=data["planned_start"],
        planned_end=data["planned_end"],
        budget_tzs=data.get("budget_tzs"),
        beneficiary_estimate=data.get("beneficiary_estimate"),
        created_by=actor,
    )
    _log(events.PROJECT_ADDED, actor, "projects.Project", project.pk, number=project.number)
    return project


@transaction.atomic
def change_project(actor, project_id, data) -> Project:
    _need(actor, "EDIT")
    project = _locked(project_id)
    _not_final(project)
    changed = {}
    for field, maximum in (("title", 160), ("objective", 1000)):
        if field in data:
            value = _text(data[field], field, maximum, required=True)
            if value != getattr(project, field):
                setattr(project, field, value)
                changed[field] = "changed"
    for field in ("planned_start", "planned_end", "beneficiary_estimate", "budget_tzs"):
        if field in data and data[field] != getattr(project, field):
            changed[field] = [str(getattr(project, field)), str(data[field])]
            setattr(project, field, data[field])
    _dates(project.planned_start, project.planned_end)
    if changed:
        project.save()
        _log(
            events.PROJECT_CHANGED,
            actor,
            "projects.Project",
            project.pk,
            number=project.number,
            changes=changed,
        )
    return project


def _open_request(project):
    return (
        project.approval_request is not None
        and __import__("apps.approvals.models", fromlist=["ApprovalRequest"])
        .ApprovalRequest.objects.filter(pk=project.approval_request, status__in=OPEN_STATUSES)
        .exists()
    )


def _raise(actor, project, request_type, title, description, extra):
    request = approvals.raise_request(
        actor,
        request_type=request_type,
        title=title,
        description=description,
        department_id=project.department_id,
        amount=project.budget_tzs,
        payload={
            "project_id": str(project.pk),
            "number": project.number,
            "title": project.title,
            "budget_tzs": project.budget_tzs,
            **extra,
        },
    )
    project.approval_request = request.pk
    project.save(update_fields=["approval_request"])
    _log(
        events.PROJECT_REQUEST_SENT,
        actor,
        "projects.Project",
        project.pk,
        number=project.number,
        request_type=request_type,
    )
    return request


@transaction.atomic
def request_start(actor, project_id):
    _need(actor, "EDIT")
    project = _locked(project_id)
    if project.status != "PLANNED":
        _invalid("project", "Only a planned project can be sent for approval to start.")
    if _open_request(project):
        _invalid("project", "A request for this project is already waiting for approval.")
    if not project.milestones.exclude(status="DROPPED").exists():
        _invalid("project", "Add at least one milestone before asking to start.")
    return _raise(
        actor,
        project,
        PROJECT_START,
        f"Start project {project.number}",
        project.objective,
        {"outcome": "START"},
    )


@transaction.atomic
def request_closure(actor, project_id, outcome, note):
    _need(actor, "EDIT")
    project = _locked(project_id)
    if project.status not in ("ACTIVE", "ON_HOLD"):
        _invalid("project", "Only a started project can be closed.")
    if outcome not in ("COMPLETED", "TERMINATED"):
        _invalid("outcome", "Choose completed or ended early.")
    note = _text(note, "note", 1000, required=True, minimum=20)
    if _open_request(project):
        _invalid("project", "A request for this project is already waiting for approval.")
    if outcome == "COMPLETED" and project.milestones.filter(status="PENDING").exists():
        _invalid("project", "Finish or drop every pending milestone before completing the project.")
    return _raise(
        actor,
        project,
        PROJECT_CLOSURE,
        f"Close project {project.number} ({outcome.lower()})",
        note,
        {"outcome": outcome, "note": note},
    )


def decided(request, actor, *, approved):
    project = _locked(request.payload.get("project_id"))
    project.approval_request = None
    if approved and request.request_type == PROJECT_START and project.status == "PLANNED":
        project.status = "ACTIVE"
        project.actual_start = date.today()
        event = events.PROJECT_STARTED
    elif (
        approved
        and request.request_type == PROJECT_CLOSURE
        and project.status
        in (
            "ACTIVE",
            "ON_HOLD",
        )
    ):
        project.status = request.payload["outcome"]
        project.closed_on = date.today()
        project.closing_note = request.payload.get("note", "")[:1000]
        event = events.PROJECT_CLOSED
    else:
        event = events.PROJECT_REQUEST_REFUSED
    project.save()
    _log(
        event,
        actor,
        "projects.Project",
        project.pk,
        number=project.number,
        status=project.status,
    )


@transaction.atomic
def cancel_planned(actor, project_id, reason):
    _need(actor, "EDIT")
    project = _locked(project_id)
    if project.status != "PLANNED" or _open_request(project):
        _invalid("project", "Only a planned project with no request waiting can be cancelled.")
    project.closing_note = _text(reason, "reason", 1000, required=True, minimum=10)
    project.status = "CANCELLED"
    project.closed_on = date.today()
    project.save()
    _log(
        events.PROJECT_CLOSED,
        actor,
        "projects.Project",
        project.pk,
        number=project.number,
        status="CANCELLED",
    )
    return project


@transaction.atomic
def set_hold(actor, project_id, hold: bool, reason):
    _need(actor, "EDIT")
    project = _locked(project_id)
    want, have = ("ON_HOLD", "ACTIVE") if hold else ("ACTIVE", "ON_HOLD")
    if project.status != have:
        _invalid("project", "That change does not apply to this project's current status.")
    reason = _text(reason, "reason", 300, required=True, minimum=10)
    project.status = want
    project.save(update_fields=["status"])
    ProgressNote.objects.create(
        project=project,
        text=("Put on hold: " if hold else "Resumed: ") + reason,
        recorded_by=actor,
    )
    _log(
        events.PROJECT_HOLD_CHANGED,
        actor,
        "projects.Project",
        project.pk,
        number=project.number,
        status=want,
    )
    return project


@transaction.atomic
def add_milestone(actor, data) -> Milestone:
    _need(actor, "EDIT")
    project = _locked(data["project"])
    _not_final(project)
    row = Milestone.objects.create(
        project=project,
        title=_text(data["title"], "title", 160, required=True),
        due_date=data["due_date"],
        recorded_by=actor,
    )
    _log(
        events.PROJECT_MILESTONE_ADDED, actor, "projects.Milestone", row.pk, project=project.number
    )
    return row


@transaction.atomic
def update_milestone(actor, pk, action, note):
    _need(actor, "EDIT")
    row = Milestone.objects.select_for_update().select_related("project").filter(pk=pk).first()
    if row is None:
        _invalid("milestone", "Choose a milestone.")
    _not_final(row.project)
    if row.status != "PENDING":
        _invalid("milestone", "This milestone is already finished.")
    note = _text(
        note, "note", 300, required=action == "drop", minimum=10 if action == "drop" else 0
    )
    if action == "complete":
        if row.project.status != "ACTIVE":
            _invalid("milestone", "Milestones are completed while the project is active.")
        row.status, row.completed_on = "DONE", date.today()
    else:
        row.status = "DROPPED"
    row.note = note
    row.save()
    _log(
        events.PROJECT_MILESTONE_UPDATED,
        actor,
        "projects.Milestone",
        row.pk,
        project=row.project.number,
        status=row.status,
    )
    return row


@transaction.atomic
def add_note(actor, data) -> ProgressNote:
    _need(actor, "EDIT")
    project = _locked(data["project"])
    if project.status not in ("ACTIVE", "ON_HOLD"):
        _invalid("project", "Progress notes are added while a project is running.")
    row = ProgressNote.objects.create(
        project=project,
        text=_text(data["text"], "text", 1000, required=True, minimum=5),
        percent_complete=data.get("percent_complete"),
        recorded_by=actor,
    )
    _log(events.PROJECT_NOTE_ADDED, actor, "projects.ProgressNote", row.pk, project=project.number)
    return row


def summary() -> dict:
    today = date.today()
    live = Project.objects.filter(status__in=("ACTIVE", "ON_HOLD"))
    return {
        "planned": Project.objects.filter(status="PLANNED").count(),
        "active": Project.objects.filter(status="ACTIVE").count(),
        "on_hold": Project.objects.filter(status="ON_HOLD").count(),
        "completed": Project.objects.filter(status="COMPLETED").count(),
        "overdue_milestones": Milestone.objects.filter(
            status="PENDING", due_date__lt=today, project__in=live
        ).count(),
        "live_budget_tzs": live.aggregate(t=Coalesce(Sum("budget_tzs"), 0))["t"],
        "live_spent_tzs": sum(spent_tzs(p) for p in live),
        "note": "Budgets are planning figures. Spending is not blocked at the budget.",
    }
