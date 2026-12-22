"""All changes to education records go through here, audited in the same transaction.
Audit metadata carries the admission number and ids only, never scores or remarks (rule 7)."""

from datetime import date, timedelta  # noqa: F401
from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.approvals import services as approvals
from apps.audit import events
from apps.audit.service import record as audit
from apps.children.models import Child
from apps.rbac.permissions import can

from .models import (
    Assessment,
    AssessmentType,
    Attendance,
    EducationProfile,
    Enrolment,
    GradeBand,
    GradeScale,
    School,
)

OBJECT = "children.Child"
LOW_ATTENDANCE = 80  # percent; a prompt to look, not a judgement
SCHOOL_AGE = (4, 18)


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _clean(value, field, *, maximum=2000, required=True):
    value = (value or "").strip()
    if required and not value:
        _invalid(field, "This is required.")
    if len(value) > maximum:
        _invalid(field, f"Keep this under {maximum} characters.")
    return value


def _need(user, action):
    if not can(user, "education", action):
        raise PermissionDenied("You do not have permission to do this.")


def get_child(user, pk) -> Child:
    """The child, or 404. Needs education VIEW and basic child access."""
    if not (can(user, "education", "VIEW") and can(user, "children", "VIEW")):
        raise NotFound()
    try:
        return Child.objects.get(pk=pk)
    except Child.DoesNotExist:
        raise NotFound() from None


def _log(event, actor, child, **metadata):
    audit(
        event,
        actor=actor,
        object_type=OBJECT,
        object_id=child.pk,
        metadata={"admission_number": child.admission_number, **metadata},
    )


def record_view(actor, child, section="record"):
    _log(events.EDUCATION_VIEWED, actor, child, section=section)


def _year(value):
    if not (2000 <= value <= date.today().year + 1):
        _invalid("year", "Enter a sensible school year.")


def _corrected(model, child, pk):
    if not pk:
        return None
    original = model.objects.filter(pk=pk, child=child).first()
    if original is None:
        _invalid("corrects", "That entry does not belong to this child.")
    return original


def _enrolment(child, pk):
    enrolment = Enrolment.objects.filter(pk=pk, child=child).first()
    if enrolment is None:
        _invalid("enrolment", "Choose one of this child's enrolments.")
    return enrolment


# --- Schools --------------------------------------------------------------------------------


@transaction.atomic
def add_school(actor, data) -> School:
    _need(actor, "CREATE")
    name = _clean(data["name"], "name", maximum=160)
    if School.objects.filter(name__iexact=name).exists():
        _invalid("name", "A school with this name already exists.")
    school = School.objects.create(
        name=name,
        level=data["level"],
        location=_clean(data.get("location"), "location", maximum=160, required=False),
        created_by=actor,
    )
    audit(
        events.EDUCATION_SCHOOL_CHANGED,
        actor=actor,
        object_type="education.School",
        object_id=school.pk,
        metadata={"action": "created"},
    )
    return school


# --- The child's education record -----------------------------------------------------------


@transaction.atomic
def update_profile(actor, child_id, data) -> EducationProfile:
    _need(actor, "EDIT")
    child = get_child(actor, child_id)
    profile, _ = EducationProfile.objects.select_for_update().get_or_create(
        child=child, defaults={"updated_by": actor}
    )
    if "version" in data and data["version"] != profile.version:
        _invalid("version", "Someone else changed this record. Reload it.")
    changed = []
    for field in ("previous_schooling", "learning_needs", "support_plan", "aspirations"):
        if field in data:
            value = _clean(data[field], field, maximum=4000, required=False)
            if value != getattr(profile, field):
                setattr(profile, field, value)
                changed.append(field)
    if changed:
        profile.version += 1
        profile.updated_by = actor
        profile.save()
        _log(events.EDUCATION_PROFILE_UPDATED, actor, child, fields=changed)
    return profile


@transaction.atomic
def enrol(actor, child_id, data) -> Enrolment:
    _need(actor, "CREATE")
    child = Child.objects.select_for_update().get(pk=get_child(actor, child_id).pk)
    if child.status not in ("RESIDENTIAL", "OUTREACH"):
        _invalid("child", "Only children in care can be enrolled.")
    if Enrolment.objects.filter(child=child, status="ACTIVE").exists():
        _invalid("school", "This child is already attending a school. End that enrolment first.")
    school = School.objects.filter(pk=data["school"], is_active=True).first()
    if school is None:
        _invalid("school", "Choose a school from the list.")
    _year(data["year"])
    if data["started_on"] > date.today():
        _invalid("started_on", "The start date cannot be in the future.")
    entry = Enrolment.objects.create(
        child=child,
        school=school,
        class_name=_clean(data["class_name"], "class_name", maximum=40),
        year=data["year"],
        started_on=data["started_on"],
        created_by=actor,
    )
    _log(events.EDUCATION_RECORD_ADDED, actor, child, record="enrolment", record_id=str(entry.pk))
    return entry


@transaction.atomic
def end_enrolment(actor, enrolment_id, *, status, ended_on, reason) -> Enrolment:
    _need(actor, "EDIT")
    try:
        entry = Enrolment.objects.select_for_update().get(pk=enrolment_id)
    except Enrolment.DoesNotExist:
        raise NotFound() from None
    child = get_child(actor, entry.child_id)
    if entry.status != "ACTIVE":
        _invalid("enrolment", "This enrolment has already ended.")
    if status not in ("COMPLETED", "TRANSFERRED", "WITHDRAWN"):
        _invalid("status", "Choose completed, transferred or withdrawn.")
    if ended_on < entry.started_on or ended_on > date.today():
        _invalid("ended_on", "Enter a date between the start and today.")
    entry.status = status
    entry.ended_on = ended_on
    entry.end_reason = _clean(reason, "reason", maximum=300)
    entry.ended_by = actor
    entry.save()
    _log(events.EDUCATION_ENROLMENT_ENDED, actor, child, record_id=str(entry.pk), status=status)
    return entry


def active_scale():
    return GradeScale.objects.filter(is_active=True, state="ACTIVE").first()


def grade_for(scale, percent):
    """The grade whose band starts at or below this percentage (highest such start)."""
    if scale is None:
        return ""
    band = scale.bands.filter(min_percent__lte=percent).order_by("-min_percent").first()
    return band.grade if band else ""


@transaction.atomic
def add_assessment(actor, child_id, data) -> Assessment:
    _need(actor, "CREATE")
    child = get_child(actor, child_id)
    enrolment = _enrolment(child, data["enrolment"])
    _year(data["year"])
    kind = AssessmentType.objects.filter(pk=data["assessment_type"], is_active=True).first()
    if kind is None:
        _invalid("assessment_type", "Choose a type from the list.")
    score = Decimal(data["score"])
    maximum = Decimal(data.get("max_score") if data.get("max_score") is not None else 100)
    if not (1 <= maximum <= 1000):
        _invalid("max_score", "The maximum score must be between 1 and 1000.")
    if not (0 <= score <= maximum):
        _invalid("score", "The score must be between 0 and the maximum score.")
    scale = active_scale()
    percent = score * 100 / maximum
    entry = Assessment.objects.create(
        child=child,
        enrolment=enrolment,
        year=data["year"],
        term=data["term"],
        assessment_type=kind,
        subject=_clean(data["subject"], "subject", maximum=80),
        score=score,
        max_score=maximum,
        grade=grade_for(scale, percent),  # worked out here; the client cannot dictate it
        grade_scale=scale,
        remarks=_clean(data.get("remarks"), "remarks", maximum=500, required=False),
        corrects=_corrected(Assessment, child, data.get("corrects")),
        author=actor,
    )
    _log(events.EDUCATION_RECORD_ADDED, actor, child, record="assessment", record_id=str(entry.pk))
    return entry


# --- Grading scales and assessment types (configuration, D-140) -------------------------------


@transaction.atomic
def propose_grade_scale(actor, *, name, reason, bands):
    """Propose a new version of the scale. It does not become active until the Executive
    Director approves it (D-149); the proposer cannot approve their own proposal. Earlier
    versions and every grade already given stay exactly as they were."""
    _need(actor, "EDIT")
    name = _clean(name, "name", maximum=80)
    if not (2 <= len(bands) <= 15):
        _invalid("bands", "A scale needs between 2 and 15 grades.")
    cleaned = []
    for band in bands:
        grade = _clean(band["grade"], "bands", maximum=20)
        cleaned.append((grade, Decimal(band["min_percent"]), (band.get("meaning") or "").strip()))
    if len({g.lower() for g, _, _ in cleaned}) != len(cleaned):
        _invalid("bands", "Each grade name can be used once.")
    starts = sorted(p for _, p, _ in cleaned)
    if len(set(starts)) != len(starts):
        _invalid("bands", "Two grades cannot start at the same percentage.")
    if starts[0] != 0:
        _invalid("bands", "The lowest grade must start at 0%, so every score gets a grade.")
    if starts[-1] > 100:
        _invalid("bands", "A grade cannot start above 100%.")
    if GradeScale.objects.filter(state="PROPOSED").exists():
        _invalid("bands", "A grading scale is already waiting for approval.")
    last = GradeScale.objects.select_for_update().order_by("-version_number").first()
    active = active_scale()
    scale = GradeScale.objects.create(
        name=name,
        version_number=(last.version_number + 1) if last else 1,
        is_active=False,
        state="PROPOSED",
        reason=_clean(reason, "reason", maximum=300, required=active is not None),
        created_by=actor,
    )
    for grade, start, meaning in cleaned:
        GradeBand.objects.create(scale=scale, grade=grade, min_percent=start, meaning=meaning)
    request = approvals.request_grade_scale_change(actor, scale=scale, reason=scale.reason)
    audit(
        events.EDUCATION_GRADE_SCALE_CHANGED,
        actor=actor,
        object_type="education.GradeScale",
        object_id=scale.pk,
        metadata={
            "action": "proposed",
            "version": scale.version_number,
            "request_number": request.request_number,
            "grades": len(cleaned),
        },
    )
    return scale, request


def apply_grade_scale(request, approver):
    """Called by the Approval Centre when the Executive Director approves."""
    scale = GradeScale.objects.select_for_update().get(pk=request.payload["scale_id"])
    GradeScale.objects.filter(is_active=True).update(is_active=False, state="SUPERSEDED")
    scale.is_active = True
    scale.state = "ACTIVE"
    scale.save(update_fields=["is_active", "state"])
    audit(
        events.EDUCATION_GRADE_SCALE_CHANGED,
        actor=approver,
        object_type="education.GradeScale",
        object_id=scale.pk,
        metadata={
            "action": "activated",
            "version": scale.version_number,
            "request_number": request.request_number,
            "proposed_by": request.requester.username,
        },
    )


def scale_proposal_closed(request):
    """The proposal was rejected or withdrawn: keep it for the record, never active."""
    GradeScale.objects.filter(pk=request.payload.get("scale_id"), state="PROPOSED").update(
        state="REJECTED"
    )


@transaction.atomic
def add_assessment_type(actor, name) -> AssessmentType:
    _need(actor, "CREATE")
    name = _clean(name, "name", maximum=60)
    if AssessmentType.objects.filter(name__iexact=name).exists():
        _invalid("name", "This type already exists.")
    kind = AssessmentType.objects.create(name=name)
    audit(
        events.EDUCATION_ASSESSMENT_TYPE_CHANGED,
        actor=actor,
        object_type="education.AssessmentType",
        object_id=kind.pk,
        metadata={"action": "created"},
    )
    return kind


@transaction.atomic
def add_attendance(actor, child_id, data) -> Attendance:
    _need(actor, "CREATE")
    child = get_child(actor, child_id)
    enrolment = _enrolment(child, data["enrolment"])
    _year(data["year"])
    if data["days_present"] > data["days_open"]:
        _invalid("days_present", "Days present cannot be more than days the school was open.")
    if data["days_open"] == 0:
        _invalid("days_open", "Enter how many days the school was open.")
    entry = Attendance.objects.create(
        child=child,
        enrolment=enrolment,
        year=data["year"],
        term=data["term"],
        days_open=data["days_open"],
        days_present=data["days_present"],
        corrects=_corrected(Attendance, child, data.get("corrects")),
        author=actor,
    )
    _log(events.EDUCATION_RECORD_ADDED, actor, child, record="attendance", record_id=str(entry.pk))
    return entry


def latest_attendance(child):
    """Per (year, term) the newest entry counts, so a correction replaces the original."""
    seen, rows = set(), []
    for a in child.attendance.order_by("-year", "-term", "-created_at"):
        if (a.year, a.term) not in seen:
            seen.add((a.year, a.term))
            rows.append(a)
    return rows


def needs_attention():
    """Children in care of school age with no school, and children whose latest term
    attendance is under 80%. A prompt for the education officer, not a verdict."""
    today = timezone.localdate()
    items = []
    in_care = Child.objects.filter(status__in=["RESIDENTIAL", "OUTREACH"], is_archived=False)
    enrolled = set(Enrolment.objects.filter(status="ACTIVE").values_list("child_id", flat=True))
    for child in in_care.exclude(Q(pk__in=enrolled)):
        age = (today - child.date_of_birth).days // 365
        if SCHOOL_AGE[0] <= age <= SCHOOL_AGE[1]:
            items.append(("NOT_ENROLLED", child, f"Age {age}"))
    for child in in_care.filter(pk__in=enrolled):
        rows = latest_attendance(child)
        if rows:
            a = rows[0]
            percent = round(100 * a.days_present / a.days_open)
            if percent < LOW_ATTENDANCE:
                items.append(("LOW_ATTENDANCE", child, f"{percent}% in term {a.term}, {a.year}"))
    return items
