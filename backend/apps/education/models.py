"""Education records for children (Phase Two, Slice 15).

Child-linked tables are CHILD_SENSITIVE (D-H1): central database only, never on a device.
Assessments and attendance are append-only (database triggers, migration 0002); enrolments are
ended, never deleted.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.children.models import CHILD_SENSITIVE_POLICY, Child
from apps.core.models import ONLINE_ONLY

User = settings.AUTH_USER_MODEL


class School(models.Model):
    """A school or training centre children attend. Not child data."""

    SYNC_POLICY = ONLINE_ONLY

    class Level(models.TextChoices):
        NURSERY = "NURSERY", "Nursery"
        PRIMARY = "PRIMARY", "Primary"
        SECONDARY = "SECONDARY", "Secondary"
        VOCATIONAL = "VOCATIONAL", "Vocational or college"
        SPECIAL = "SPECIAL", "Special needs school"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160, unique=True)
    level = models.CharField(max_length=12, choices=Level.choices)
    location = models.CharField(max_length=160, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class EducationProfile(models.Model):
    """Standing education facts and support needs. One per child; versioned."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.OneToOneField(Child, on_delete=models.PROTECT, related_name="education_profile")
    previous_schooling = models.TextField(blank=True)
    learning_needs = models.TextField(blank=True)
    support_plan = models.TextField(blank=True)
    aspirations = models.TextField(blank=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")

    def __str__(self):
        return str(self.pk)


class Enrolment(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Attending"
        COMPLETED = "COMPLETED", "Completed"
        TRANSFERRED = "TRANSFERRED", "Transferred"
        WITHDRAWN = "WITHDRAWN", "Withdrawn"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="enrolments")
    school = models.ForeignKey(School, on_delete=models.PROTECT, related_name="enrolments")
    class_name = models.CharField(max_length=40)
    year = models.PositiveSmallIntegerField()
    started_on = models.DateField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.ACTIVE)
    ended_on = models.DateField(null=True, blank=True)
    end_reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    ended_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["status", "-started_on"]
        constraints = [
            models.UniqueConstraint(
                fields=["child"],
                condition=Q(status="ACTIVE"),
                name="one_active_enrolment_per_child",
            ),
        ]

    def __str__(self):
        return str(self.pk)


class Assessment(models.Model):
    """One subject result for a term. Append-only; corrections point at the original."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="assessments")
    enrolment = models.ForeignKey(Enrolment, on_delete=models.PROTECT, related_name="assessments")
    year = models.PositiveSmallIntegerField()
    term = models.PositiveSmallIntegerField()
    subject = models.CharField(max_length=80)
    score = models.DecimalField(max_digits=5, decimal_places=1)
    grade = models.CharField(max_length=10, blank=True)
    remarks = models.CharField(max_length=500, blank=True)
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    author = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "-term", "subject", "-created_at"]
        constraints = [
            models.CheckConstraint(
                name="assessment_score_0_100",
                condition=Q(score__gte=0) & Q(score__lte=100),
            ),
            models.CheckConstraint(
                name="assessment_term_1_to_3", condition=Q(term__gte=1, term__lte=3)
            ),
        ]

    def __str__(self):
        return str(self.pk)


class Attendance(models.Model):
    """Days open and days present for a term. Append-only; the latest entry for a term counts."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="attendance")
    enrolment = models.ForeignKey(Enrolment, on_delete=models.PROTECT, related_name="attendance")
    year = models.PositiveSmallIntegerField()
    term = models.PositiveSmallIntegerField()
    days_open = models.PositiveSmallIntegerField()
    days_present = models.PositiveSmallIntegerField()
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    author = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "-term", "-created_at"]
        constraints = [
            models.CheckConstraint(
                name="attendance_present_within_open",
                condition=Q(days_present__lte=models.F("days_open")),
            ),
            models.CheckConstraint(
                name="attendance_term_1_to_3", condition=Q(term__gte=1, term__lte=3)
            ),
        ]

    def __str__(self):
        return str(self.pk)
