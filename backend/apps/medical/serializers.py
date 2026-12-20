"""Medical input shapes (content only) and outputs."""

from rest_framework import serializers

from apps.children.serializers import basic
from apps.core import documents as store

from .models import Consultation


def _name(user):
    return user.full_name if user else None


class ProfileInput(serializers.Serializer):
    blood_group = serializers.CharField(max_length=10, required=False, allow_blank=True)
    allergies = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    chronic_conditions = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    disabilities = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    version = serializers.IntegerField(required=False, min_value=1)


class ConsultationInput(serializers.Serializer):
    seen_on = serializers.DateField()
    kind = serializers.ChoiceField(choices=[c for c, _ in Consultation.Kind.choices])
    complaint = serializers.CharField(max_length=4000)
    findings = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    diagnosis = serializers.CharField(max_length=2000, required=False, allow_blank=True)
    treatment = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    follow_up_on = serializers.DateField(required=False, allow_null=True)
    corrects = serializers.UUIDField(required=False, allow_null=True)


class ImmunisationInput(serializers.Serializer):
    vaccine = serializers.CharField(max_length=120)
    dose = serializers.CharField(max_length=40, required=False, allow_blank=True)
    given_on = serializers.DateField()
    next_due_on = serializers.DateField(required=False, allow_null=True)
    corrects = serializers.UUIDField(required=False, allow_null=True)


class MeasurementInput(serializers.Serializer):
    measured_on = serializers.DateField()
    weight_kg = serializers.DecimalField(
        max_digits=5, decimal_places=2, required=False, allow_null=True
    )
    height_cm = serializers.DecimalField(
        max_digits=5, decimal_places=1, required=False, allow_null=True
    )
    corrects = serializers.UUIDField(required=False, allow_null=True)


class MedicationInput(serializers.Serializer):
    medicine = serializers.CharField(max_length=160)
    dose = serializers.CharField(max_length=80)
    frequency = serializers.CharField(max_length=80)
    started_on = serializers.DateField()
    planned_end_on = serializers.DateField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class StopInput(serializers.Serializer):
    stopped_on = serializers.DateField()
    reason = serializers.CharField(max_length=300)


def profile(p) -> dict:
    if p is None:
        return {
            "blood_group": "",
            "allergies": "",
            "chronic_conditions": "",
            "disabilities": "",
            "notes": "",
            "version": 0,
        }
    return {
        "blood_group": p.blood_group,
        "allergies": p.allergies,
        "chronic_conditions": p.chronic_conditions,
        "disabilities": p.disabilities,
        "notes": p.notes,
        "version": p.version,
    }


def consultation(c) -> dict:
    return {
        "id": str(c.pk),
        "seen_on": c.seen_on.isoformat(),
        "kind": c.kind,
        "kind_label": c.get_kind_display(),
        "complaint": c.complaint,
        "findings": c.findings,
        "diagnosis": c.diagnosis,
        "treatment": c.treatment,
        "follow_up_on": c.follow_up_on.isoformat() if c.follow_up_on else None,
        "corrects": str(c.corrects_id) if c.corrects_id else None,
        "author": _name(c.author),
        "created_at": c.created_at.isoformat(),
    }


def immunisation(i) -> dict:
    return {
        "id": str(i.pk),
        "vaccine": i.vaccine,
        "dose": i.dose,
        "given_on": i.given_on.isoformat(),
        "next_due_on": i.next_due_on.isoformat() if i.next_due_on else None,
        "corrects": str(i.corrects_id) if i.corrects_id else None,
        "author": _name(i.author),
    }


def measurement(m) -> dict:
    return {
        "id": str(m.pk),
        "measured_on": m.measured_on.isoformat(),
        "weight_kg": str(m.weight_kg) if m.weight_kg is not None else None,
        "height_cm": str(m.height_cm) if m.height_cm is not None else None,
        "corrects": str(m.corrects_id) if m.corrects_id else None,
        "author": _name(m.author),
    }


def medication(m) -> dict:
    return {
        "id": str(m.pk),
        "medicine": m.medicine,
        "dose": m.dose,
        "frequency": m.frequency,
        "started_on": m.started_on.isoformat(),
        "planned_end_on": m.planned_end_on.isoformat() if m.planned_end_on else None,
        "reason": m.reason,
        "status": m.status,
        "stopped_on": m.stopped_on.isoformat() if m.stopped_on else None,
        "stop_reason": m.stop_reason,
        "prescribed_by": _name(m.prescribed_by),
    }


def record(child, user) -> dict:
    p = getattr(child, "medical_profile", None) if hasattr(child, "medical_profile") else None
    return {
        "child": basic(child),
        "profile": profile(p),
        "consultations": [consultation(c) for c in child.consultations.all()],
        "immunisations": [immunisation(i) for i in child.immunisations.all()],
        "measurements": [measurement(m) for m in child.measurements.all()],
        "medications": [medication(m) for m in child.medications.all()],
        "attachments": [
            store.payload(d, user) for d in store.list_for(user, "child_medical", child.pk)
        ],
        "can_attach_files": store.PARENTS["child_medical"].can_attach(user, child.pk),
    }
