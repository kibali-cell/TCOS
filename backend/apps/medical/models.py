"""Medical records for children (Phase Two, Slice 14).

CHILD_SENSITIVE like the case record (D-H1, D-130): central database only, never on a device.
Clinical entries (consultations, immunisations, growth measurements) are append-only: the
database refuses to change or remove them (migration 0002); a mistake is corrected by a new
entry that points at the old one.
"""

import uuid

from django.conf import settings
from django.db import models

from apps.children.models import CHILD_SENSITIVE_POLICY, Child

User = settings.AUTH_USER_MODEL


class MedicalProfile(models.Model):
    """The standing facts clinicians need at a glance. One per child; versioned."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.OneToOneField(Child, on_delete=models.PROTECT, related_name="medical_profile")
    blood_group = models.CharField(max_length=10, blank=True)
    allergies = models.TextField(blank=True)
    chronic_conditions = models.TextField(blank=True)
    disabilities = models.TextField(blank=True)
    notes = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")

    def __str__(self):
        return str(self.pk)


class Consultation(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Kind(models.TextChoices):
        ILLNESS = "ILLNESS", "Illness"
        CHECKUP = "CHECKUP", "Check-up"
        INJURY = "INJURY", "Injury"
        DENTAL = "DENTAL", "Dental"
        MENTAL_HEALTH = "MENTAL_HEALTH", "Mental health"
        REFERRAL = "REFERRAL", "Referral to hospital or clinic"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="consultations")
    seen_on = models.DateField()
    kind = models.CharField(max_length=20, choices=Kind.choices)
    complaint = models.TextField()
    findings = models.TextField(blank=True)
    diagnosis = models.TextField(blank=True)
    treatment = models.TextField(blank=True)
    follow_up_on = models.DateField(null=True, blank=True)
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    author = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-seen_on", "-created_at"]

    def __str__(self):
        return str(self.pk)


class Immunisation(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="immunisations")
    vaccine = models.CharField(max_length=120)
    dose = models.CharField(max_length=40, blank=True)
    given_on = models.DateField()
    next_due_on = models.DateField(null=True, blank=True)
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    author = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-given_on", "-created_at"]

    def __str__(self):
        return str(self.pk)


class Measurement(models.Model):
    """Growth: weight and height at a date. At least one value."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="measurements")
    measured_on = models.DateField()
    weight_kg = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    height_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    author = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-measured_on", "-created_at"]
        constraints = [
            models.CheckConstraint(
                name="measurement_has_a_value",
                condition=models.Q(weight_kg__isnull=False) | models.Q(height_cm__isnull=False),
            ),
        ]

    def __str__(self):
        return str(self.pk)


class Medication(models.Model):
    """A course of medicine. May be stopped (status change, audited); never deleted."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        STOPPED = "STOPPED", "Stopped"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="medications")
    medicine = models.CharField(max_length=160)
    dose = models.CharField(max_length=80)
    frequency = models.CharField(max_length=80)
    started_on = models.DateField()
    planned_end_on = models.DateField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.ACTIVE)
    stopped_on = models.DateField(null=True, blank=True)
    stop_reason = models.CharField(max_length=300, blank=True)
    prescribed_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    stopped_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "-started_on"]

    def __str__(self):
        return str(self.pk)
