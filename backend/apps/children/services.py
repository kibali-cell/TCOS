"""All changes to child records go through here, with the audit event in the same transaction.

The audit metadata carries the admission number and ids, never the child's name or the text of
a note (rule 7: no sensitive child data in logs).
"""

from datetime import date

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.approvals import services as approvals
from apps.approvals.models import CHILD_ADMISSION, CHILD_EXIT, ApprovalRequest
from apps.audit import events
from apps.audit.service import record as audit
from apps.rbac.permissions import can

from . import access
from .models import (
    CarePlan,
    CarePlanReview,
    CaseNote,
    Child,
    ChildSequence,
    ConcernUpdate,
    Guardian,
    Placement,
    RestrictedAccess,
    SafeguardingConcern,
)

OBJECT = "children.Child"
EXIT_STATUSES = ("REINTEGRATED", "EXITED")
ADMIT_STATUSES = ("RESIDENTIAL", "OUTREACH")


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _forbid(message="You do not have permission to do this."):
    raise PermissionDenied(message)


def _need(user, module, action):
    if not can(user, module, action):
        _forbid()


def _clean(value, field, *, minimum=1, maximum=5000):
    value = (value or "").strip()
    if len(value) < minimum:
        _invalid(
            field, "This is required." if minimum == 1 else f"Write at least {minimum} characters."
        )
    if len(value) > maximum:
        _invalid(field, f"Keep this under {maximum} characters.")
    return value


def _log(event, actor, child, **metadata):
    audit(
        event,
        actor=actor,
        object_type=OBJECT,
        object_id=child.pk,
        metadata={"admission_number": child.admission_number, **metadata},
    )


def _next_admission_number() -> str:
    year = timezone.now().year
    key = f"TCH-{year}"
    ChildSequence.objects.bulk_create([ChildSequence(key=key)], ignore_conflicts=True)
    row = ChildSequence.objects.select_for_update().get(key=key)
    row.last_value += 1
    row.save(update_fields=["last_value"])
    return f"{key}-{row.last_value:04d}"


def get_child(user, pk) -> Child:
    """The child, or 404. Basic tier needed. Archived children are still readable."""
    if not access.can_see_basic(user):
        raise NotFound()
    try:
        return Child.objects.get(pk=pk)
    except Child.DoesNotExist:
        raise NotFound() from None


# --- The child ------------------------------------------------------------------------------


@transaction.atomic
def create_child(actor, data) -> Child:
    _need(actor, "children", "CREATE")
    dob = data["date_of_birth"]
    if dob > date.today():
        _invalid("date_of_birth", "The date of birth cannot be in the future.")
    child = Child.objects.create(
        admission_number=_next_admission_number(),
        first_name=_clean(data["first_name"], "first_name", maximum=80),
        last_name=_clean(data["last_name"], "last_name", maximum=80),
        date_of_birth=dob,
        dob_estimated=bool(data.get("dob_estimated")),
        sex=data["sex"],
        background=(data.get("background") or "").strip(),
        created_by=actor,
        updated_by=actor,
    )
    _log(events.CHILD_CREATED, actor, child)
    return child


@transaction.atomic
def update_child(actor, child_id, data) -> Child:
    _need(actor, "children", "EDIT")
    child = Child.objects.select_for_update().get(pk=child_id)
    if "version" in data and data["version"] != child.version:
        raise ApiValidationError({"version": ["Someone else changed this record. Reload it."]})
    changed = []
    for field in ("first_name", "last_name", "dob_estimated", "sex"):
        if field in data and data[field] != getattr(child, field):
            setattr(child, field, data[field])
            changed.append(field)
    if "date_of_birth" in data and data["date_of_birth"] != child.date_of_birth:
        if data["date_of_birth"] > date.today():
            _invalid("date_of_birth", "The date of birth cannot be in the future.")
        child.date_of_birth = data["date_of_birth"]
        changed.append("date_of_birth")
    if "background" in data:
        _need(actor, "social_welfare", "EDIT")
        if data["background"] != child.background:
            child.background = data["background"].strip()
            changed.append("background")
    if changed:
        child.version += 1
        child.updated_by = actor
        child.save()
        _log(events.CHILD_UPDATED, actor, child, fields=changed)  # field names only
    return child


def record_view(actor, child, section="profile"):
    """Opening a child's record is itself an audited act (D-127)."""
    audit(
        events.CHILD_VIEWED,
        actor=actor,
        object_type=OBJECT,
        object_id=child.pk,
        metadata={"admission_number": child.admission_number, "section": section},
    )


# --- Admission and exit (decided by the Executive Director) ---------------------------------


@transaction.atomic
def request_admission(actor, child_id, *, target_status, admission_date, reason):
    _need(actor, "children", "EDIT")
    child = Child.objects.select_for_update().get(pk=child_id)
    if child.status != "PENDING_ADMISSION":
        _invalid("child", "This child has already been admitted.")
    if target_status not in ADMIT_STATUSES:
        _invalid("target_status", "Choose residential care or outreach.")
    if admission_date > date.today():
        _invalid("admission_date", "The admission date cannot be in the future.")
    return approvals.request_child_change(
        actor,
        child=child,
        kind=CHILD_ADMISSION,
        target_status=target_status,
        effective_date=admission_date,
        reason=reason,
    )


@transaction.atomic
def request_exit(actor, child_id, *, target_status, exit_date, reason):
    _need(actor, "children", "EDIT")
    child = Child.objects.select_for_update().get(pk=child_id)
    if child.status not in ("RESIDENTIAL", "OUTREACH"):
        _invalid("child", "Only a child in care can be exited.")
    if target_status not in EXIT_STATUSES:
        _invalid("target_status", "Choose reintegrated with family, or exited.")
    if exit_date > date.today():
        _invalid("exit_date", "The date cannot be in the future.")
    if child.admitted_on and exit_date < child.admitted_on:
        _invalid("exit_date", "The exit cannot be before the admission date.")
    return approvals.request_child_change(
        actor,
        child=child,
        kind=CHILD_EXIT,
        target_status=target_status,
        effective_date=exit_date,
        reason=reason,
    )


def apply_approved_change(request: ApprovalRequest, approver) -> Child:
    """Run by the Approval Centre once the Executive Director approves (inside its transaction)."""
    payload = request.payload
    child = Child.objects.select_for_update().get(pk=payload["child_id"])
    target = payload["target_status"]
    effective = date.fromisoformat(payload["effective_date"])
    before = child.status
    if request.request_type == CHILD_ADMISSION:
        child.admitted_on = effective
        Placement.objects.create(
            child=child,
            kind=target,
            start_date=effective,
            reason="Admission approved " + request.request_number,
            created_by=request.requester,
        )
    else:
        child.exited_on = effective
        child.exit_reason = request.description[:300]
        open_placements = child.placements.filter(end_date__isnull=True)
        open_placements.update(end_date=effective)
    child.status = target
    child.version += 1
    child.updated_by = approver
    child.save()
    audit(
        events.CHILD_STATUS_CHANGED,
        actor=approver,
        object_type=OBJECT,
        object_id=child.pk,
        changes={"status": {"from": before, "to": target}},
        metadata={
            "admission_number": child.admission_number,
            "request_number": request.request_number,
            "requested_by": str(request.requester_id),
            "approved_by": str(approver.pk),
        },
    )
    approvals.notify(
        [request.requester], f"{request.request_number} approved", request.title, request
    )
    return child


def release_pending(request):
    """A rejected or cancelled admission leaves the child waiting; nothing to undo."""
    return None


# --- Welfare records -------------------------------------------------------------------------


def _welfare_child(actor, child_id, action="CREATE") -> Child:
    _need(actor, "social_welfare", action)
    child = Child.objects.select_for_update().get(pk=child_id)
    if child.is_archived:
        _invalid("child", "This record is archived.")
    return child


@transaction.atomic
def add_guardian(actor, child_id, data) -> Guardian:
    child = _welfare_child(actor, child_id)
    guardian = Guardian.objects.create(
        child=child,
        name=_clean(data["name"], "name", maximum=160),
        relationship=_clean(data["relationship"], "relationship", maximum=80),
        phone=(data.get("phone") or "").strip(),
        address=(data.get("address") or "").strip(),
        is_primary=bool(data.get("is_primary")),
        notes=(data.get("notes") or "").strip(),
        created_by=actor,
    )
    if guardian.is_primary:
        child.guardians.exclude(pk=guardian.pk).update(is_primary=False)
    _log(events.CHILD_RECORD_ADDED, actor, child, record="guardian", record_id=str(guardian.pk))
    return guardian


@transaction.atomic
def add_placement(actor, child_id, data) -> Placement:
    child = _welfare_child(actor, child_id)
    if child.status == "PENDING_ADMISSION":
        _invalid("child", "Placements start after the admission is approved.")
    placement = Placement.objects.create(
        child=child,
        kind=data["kind"],
        start_date=data["start_date"],
        end_date=data.get("end_date"),
        place=(data.get("place") or "").strip(),
        reason=(data.get("reason") or "").strip(),
        created_by=actor,
    )
    _log(events.CHILD_RECORD_ADDED, actor, child, record="placement", record_id=str(placement.pk))
    return placement


@transaction.atomic
def add_note(actor, child_id, data) -> CaseNote:
    child = _welfare_child(actor, child_id)
    level = data.get("level") or "STANDARD"
    if level == "RESTRICTED" and not access.can_see_restricted(actor, child):
        _forbid("Only the safeguarding lead or a named person may write restricted notes.")
    corrects = None
    if data.get("corrects"):
        corrects = CaseNote.objects.filter(pk=data["corrects"], child=child).first()
        if corrects is None:
            _invalid("corrects", "That note does not belong to this child.")
        if corrects.level == "RESTRICTED" and not access.can_see_restricted(actor, child):
            _forbid()
        level = corrects.level
    note = CaseNote.objects.create(
        child=child,
        level=level,
        category=_clean(data["category"], "category", maximum=40),
        text=_clean(data["text"], "text", maximum=10000),
        corrects=corrects,
        author=actor,
    )
    _log(
        events.CHILD_RECORD_ADDED,
        actor,
        child,
        record="note",
        record_id=str(note.pk),
        level=level,
    )
    return note


@transaction.atomic
def add_plan(actor, child_id, data) -> CarePlan:
    child = _welfare_child(actor, child_id)
    if data["review_due"] < data["start_date"]:
        _invalid("review_due", "The review date cannot be before the start date.")
    plan = CarePlan.objects.create(
        child=child,
        title=_clean(data["title"], "title", maximum=160),
        goals=_clean(data["goals"], "goals", maximum=10000),
        start_date=data["start_date"],
        review_due=data["review_due"],
        created_by=actor,
    )
    _log(events.CHILD_RECORD_ADDED, actor, child, record="care_plan", record_id=str(plan.pk))
    return plan


@transaction.atomic
def review_plan(actor, plan_id, data) -> CarePlan:
    _need(actor, "social_welfare", "EDIT")
    plan = CarePlan.objects.select_for_update().select_related("child").get(pk=plan_id)
    if plan.status == "CLOSED":
        _invalid("plan", "This plan is closed.")
    review = CarePlanReview.objects.create(
        plan=plan,
        reviewed_on=data["reviewed_on"],
        outcome=_clean(data["outcome"], "outcome", maximum=10000),
        next_review=data.get("next_review"),
        reviewer=actor,
    )
    if data.get("close"):
        plan.status = "CLOSED"
        plan.closed_at = timezone.now()
    elif data.get("next_review"):
        plan.review_due = data["next_review"]
    plan.save()
    _log(
        events.CHILD_RECORD_ADDED,
        actor,
        plan.child,
        record="plan_review",
        record_id=str(review.pk),
        closed=bool(data.get("close")),
    )
    return plan


# --- Safeguarding ----------------------------------------------------------------------------


@transaction.atomic
def raise_concern(actor, child_id, data) -> SafeguardingConcern:
    _need(actor, "safeguarding", "CREATE")
    child = Child.objects.select_for_update().get(pk=child_id)
    concern = SafeguardingConcern.objects.create(
        child=child,
        category=_clean(data["category"], "category", maximum=40),
        summary=_clean(data["summary"], "summary", minimum=10, maximum=10000),
        reported_by=actor,
    )
    audit(
        events.SAFEGUARDING_CONCERN_RAISED,
        actor=actor,
        object_type="children.SafeguardingConcern",
        object_id=concern.pk,
        metadata={"admission_number": child.admission_number},
    )
    from apps.accounts.models import User

    leads = [
        u
        for u in User.objects.filter(status="ACTIVE")
        if u.pk != actor.pk and can(u, "safeguarding", "VIEW")
    ]
    approvals.notify(
        leads,
        "A safeguarding concern was raised",
        f"Child {child.admission_number}. Open the safeguarding register.",
    )
    return concern


@transaction.atomic
def update_concern(actor, concern_id, data) -> SafeguardingConcern:
    concern = (
        SafeguardingConcern.objects.select_for_update().select_related("child").get(pk=concern_id)
    )
    if not (can(actor, "safeguarding", "EDIT") and access.can_see_concern(actor, concern)):
        raise NotFound()
    if concern.status == "CLOSED":
        _invalid("concern", "This concern is closed.")
    text = _clean(data["text"], "text", maximum=10000)
    ConcernUpdate.objects.create(concern=concern, text=text, author=actor)
    status = data.get("status")
    if status in ("UNDER_REVIEW", "CLOSED"):
        concern.status = status
        if status == "CLOSED":
            concern.closed_by = actor
            concern.closed_at = timezone.now()
            concern.outcome = text
        concern.save()
    audit(
        events.SAFEGUARDING_CONCERN_UPDATED,
        actor=actor,
        object_type="children.SafeguardingConcern",
        object_id=concern.pk,
        metadata={
            "admission_number": concern.child.admission_number,
            "status": concern.status,
        },
    )
    return concern


@transaction.atomic
def grant_restricted_access(actor, child_id, user_id, reason) -> RestrictedAccess:
    if not can(actor, "safeguarding", "APPROVE"):
        _forbid("Only the safeguarding lead may name who sees restricted records.")
    from apps.accounts.models import User

    child = Child.objects.get(pk=child_id)
    key = str(user_id).strip()
    people = User.objects.filter(status="ACTIVE")
    try:
        import uuid

        person = people.filter(pk=uuid.UUID(key)).first()
    except ValueError:
        person = people.filter(username__iexact=key).first()
    if person is None:
        _invalid("user", "No active staff member has that username.")
    if person.pk == actor.pk:
        _invalid("user", "You already have access as the safeguarding lead.")
    if not can(person, "children", "VIEW"):
        _invalid("user", "This person cannot see child records at all.")
    reason = _clean(reason, "reason", minimum=10, maximum=300)
    if access.named_for(person, child):
        _invalid("user", "This person already has access.")
    grant = RestrictedAccess.objects.create(
        child=child, user=person, reason=reason, granted_by=actor
    )
    _log(events.CHILD_RESTRICTED_ACCESS_GRANTED, actor, child, granted_to=str(person.pk))
    return grant


@transaction.atomic
def revoke_restricted_access(actor, grant_id) -> RestrictedAccess:
    if not can(actor, "safeguarding", "APPROVE"):
        _forbid("Only the safeguarding lead may change who sees restricted records.")
    grant = (
        RestrictedAccess.objects.select_for_update()
        .select_related("child")
        .get(pk=grant_id, revoked_at__isnull=True)
    )
    grant.revoked_at = timezone.now()
    grant.revoked_by = actor
    grant.save()
    _log(
        events.CHILD_RESTRICTED_ACCESS_REVOKED, actor, grant.child, revoked_from=str(grant.user_id)
    )
    return grant
