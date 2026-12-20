"""All changes to medical records go through here, audited in the same transaction.
Audit metadata carries the admission number and ids only: never diagnoses, medicines or
any clinical text (rule 7, D-131)."""

from datetime import date, timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.audit import events
from apps.audit.service import record as audit
from apps.children.models import Child
from apps.rbac.permissions import can

from .models import Consultation, Immunisation, Measurement, MedicalProfile, Medication

OBJECT = "children.Child"


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _clean(value, field, *, maximum=5000, required=True):
    value = (value or "").strip()
    if required and not value:
        _invalid(field, "This is required.")
    if len(value) > maximum:
        _invalid(field, f"Keep this under {maximum} characters.")
    return value


def _need(user, action):
    if not can(user, "medical", action):
        raise PermissionDenied("You do not have permission to do this.")


def get_child(user, pk) -> Child:
    """The child, or 404. Medical VIEW is the only key (a welfare officer or the Executive
    Director does not see medical records by default)."""
    if not can(user, "medical", "VIEW"):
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
    _log(events.MEDICAL_VIEWED, actor, child, section=section)


def _not_future(value, field):
    if value and value > date.today():
        _invalid(field, "This date cannot be in the future.")


def _corrected(model, child, pk):
    if not pk:
        return None
    original = model.objects.filter(pk=pk, child=child).first()
    if original is None:
        _invalid("corrects", "That entry does not belong to this child.")
    return original


@transaction.atomic
def update_profile(actor, child_id, data) -> MedicalProfile:
    _need(actor, "EDIT")
    child = get_child(actor, child_id)
    profile, _ = MedicalProfile.objects.select_for_update().get_or_create(
        child=child, defaults={"updated_by": actor}
    )
    if "version" in data and data["version"] != profile.version:
        _invalid("version", "Someone else changed this record. Reload it.")
    changed = []
    for field in ("blood_group", "allergies", "chronic_conditions", "disabilities", "notes"):
        if field in data:
            value = _clean(data[field], field, maximum=4000, required=False)
            if value != getattr(profile, field):
                setattr(profile, field, value)
                changed.append(field)
    if changed:
        profile.version += 1
        profile.updated_by = actor
        profile.save()
        _log(events.MEDICAL_PROFILE_UPDATED, actor, child, fields=changed)
    return profile


@transaction.atomic
def add_consultation(actor, child_id, data) -> Consultation:
    _need(actor, "CREATE")
    child = get_child(actor, child_id)
    _not_future(data["seen_on"], "seen_on")
    if data.get("follow_up_on") and data["follow_up_on"] < data["seen_on"]:
        _invalid("follow_up_on", "The follow-up cannot be before the visit.")
    entry = Consultation.objects.create(
        child=child,
        seen_on=data["seen_on"],
        kind=data["kind"],
        complaint=_clean(data["complaint"], "complaint", maximum=4000),
        findings=_clean(data.get("findings"), "findings", maximum=4000, required=False),
        diagnosis=_clean(data.get("diagnosis"), "diagnosis", maximum=2000, required=False),
        treatment=_clean(data.get("treatment"), "treatment", maximum=4000, required=False),
        follow_up_on=data.get("follow_up_on"),
        corrects=_corrected(Consultation, child, data.get("corrects")),
        author=actor,
    )
    _log(
        events.MEDICAL_RECORD_ADDED,
        actor,
        child,
        record="consultation",
        record_id=str(entry.pk),
        kind=entry.kind,
    )
    return entry


@transaction.atomic
def add_immunisation(actor, child_id, data) -> Immunisation:
    _need(actor, "CREATE")
    child = get_child(actor, child_id)
    _not_future(data["given_on"], "given_on")
    if data.get("next_due_on") and data["next_due_on"] <= data["given_on"]:
        _invalid("next_due_on", "The next dose must be after this one.")
    entry = Immunisation.objects.create(
        child=child,
        vaccine=_clean(data["vaccine"], "vaccine", maximum=120),
        dose=_clean(data.get("dose"), "dose", maximum=40, required=False),
        given_on=data["given_on"],
        next_due_on=data.get("next_due_on"),
        corrects=_corrected(Immunisation, child, data.get("corrects")),
        author=actor,
    )
    _log(events.MEDICAL_RECORD_ADDED, actor, child, record="immunisation", record_id=str(entry.pk))
    return entry


@transaction.atomic
def add_measurement(actor, child_id, data) -> Measurement:
    _need(actor, "CREATE")
    child = get_child(actor, child_id)
    _not_future(data["measured_on"], "measured_on")
    weight, height = data.get("weight_kg"), data.get("height_cm")
    if weight is None and height is None:
        _invalid("weight_kg", "Record a weight, a height, or both.")
    if weight is not None and not (0 < weight < 250):
        _invalid("weight_kg", "Enter a weight between 0 and 250 kg.")
    if height is not None and not (0 < height < 250):
        _invalid("height_cm", "Enter a height between 0 and 250 cm.")
    entry = Measurement.objects.create(
        child=child,
        measured_on=data["measured_on"],
        weight_kg=weight,
        height_cm=height,
        corrects=_corrected(Measurement, child, data.get("corrects")),
        author=actor,
    )
    _log(events.MEDICAL_RECORD_ADDED, actor, child, record="measurement", record_id=str(entry.pk))
    return entry


@transaction.atomic
def prescribe(actor, child_id, data) -> Medication:
    _need(actor, "CREATE")
    child = get_child(actor, child_id)
    _not_future(data["started_on"], "started_on")
    if data.get("planned_end_on") and data["planned_end_on"] < data["started_on"]:
        _invalid("planned_end_on", "The end date cannot be before the start.")
    entry = Medication.objects.create(
        child=child,
        medicine=_clean(data["medicine"], "medicine", maximum=160),
        dose=_clean(data["dose"], "dose", maximum=80),
        frequency=_clean(data["frequency"], "frequency", maximum=80),
        started_on=data["started_on"],
        planned_end_on=data.get("planned_end_on"),
        reason=_clean(data.get("reason"), "reason", maximum=300, required=False),
        prescribed_by=actor,
    )
    _log(events.MEDICAL_RECORD_ADDED, actor, child, record="medication", record_id=str(entry.pk))
    return entry


@transaction.atomic
def stop_medication(actor, medication_id, *, stopped_on, reason) -> Medication:
    _need(actor, "EDIT")
    try:
        entry = Medication.objects.select_for_update().get(pk=medication_id)
    except Medication.DoesNotExist:
        raise NotFound() from None
    child = get_child(actor, entry.child_id)
    if entry.status != Medication.Status.ACTIVE:
        _invalid("medication", "This medicine has already been stopped.")
    _not_future(stopped_on, "stopped_on")
    if stopped_on < entry.started_on:
        _invalid("stopped_on", "It cannot be stopped before it started.")
    entry.status = Medication.Status.STOPPED
    entry.stopped_on = stopped_on
    entry.stop_reason = _clean(reason, "reason", maximum=300)
    entry.stopped_by = actor
    entry.save()
    _log(events.MEDICAL_MEDICATION_STOPPED, actor, child, record_id=str(entry.pk))
    return entry


def due_soon(days=30):
    """Follow-ups, vaccine doses and medicine courses that need attention, soonest first.
    Only entries that have not been superseded by a later one for the same child count."""
    today = timezone.localdate()
    horizon = today + timedelta(days=days)
    items = []
    consulted = Consultation.objects.filter(
        follow_up_on__isnull=False, follow_up_on__lte=horizon, child__is_archived=False
    ).exclude(Q(child__status="EXITED"))
    corrected = set(
        Consultation.objects.exclude(corrects=None).values_list("corrects_id", flat=True)
    )
    for c in consulted:
        if c.pk in corrected:
            continue
        # Done when the child has a later consultation.
        if Consultation.objects.filter(child=c.child, seen_on__gte=c.follow_up_on).exists():
            continue
        items.append(("FOLLOW_UP", c.follow_up_on, c.child, c.get_kind_display()))
    given = Immunisation.objects.filter(
        next_due_on__isnull=False, next_due_on__lte=horizon, child__is_archived=False
    ).exclude(child__status="EXITED")
    corrected_i = set(
        Immunisation.objects.exclude(corrects=None).values_list("corrects_id", flat=True)
    )
    for i in given:
        if i.pk in corrected_i:
            continue
        if Immunisation.objects.filter(
            child=i.child, vaccine__iexact=i.vaccine, given_on__gt=i.given_on
        ).exists():
            continue
        items.append(("VACCINE_DUE", i.next_due_on, i.child, i.vaccine))
    ending = Medication.objects.filter(
        status="ACTIVE", planned_end_on__isnull=False, planned_end_on__lte=horizon
    ).exclude(child__status="EXITED")
    for m in ending:
        items.append(("COURSE_ENDS", m.planned_end_on, m.child, m.medicine))
    items.sort(key=lambda row: row[1])
    return items
