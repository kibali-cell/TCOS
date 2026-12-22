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


class AssessmentType(models.Model):
    """Kinds of assessment the Home records (examination, test, assignment...). Configurable."""

    SYNC_POLICY = ONLINE_ONLY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=60, unique=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class GradeScale(models.Model):
    """The Home's grading scale. Never edited once created: a change is a new version, which
    becomes the active one. Old versions stay so every grade can be traced to the scale that
    produced it (D-140). At most one scale is active."""

    SYNC_POLICY = ONLINE_ONLY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    version_number = models.PositiveIntegerField(unique=True)
    is_active = models.BooleanField(default=False)
    # PROPOSED until the Executive Director approves it (D-149); then ACTIVE; later SUPERSEDED.
    state = models.CharField(
        max_length=12,
        default="ACTIVE",
        choices=[
            ("PROPOSED", "Awaiting approval"),
            ("ACTIVE", "In force"),
            ("SUPERSEDED", "Replaced"),
            ("REJECTED", "Not approved"),
        ],
    )
    reason = models.CharField(max_length=300, blank=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version_number"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_active"], condition=Q(is_active=True), name="one_active_grade_scale"
            ),
        ]

    def __str__(self):
        return f"{self.name} v{self.version_number}"


class GradeBand(models.Model):
    """A grade starts at ``min_percent`` and lasts until the next band's start. The first band
    must start at 0, so there are no gaps or overlaps by construction."""

    SYNC_POLICY = ONLINE_ONLY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    scale = models.ForeignKey(GradeScale, on_delete=models.PROTECT, related_name="bands")
    grade = models.CharField(max_length=20)
    min_percent = models.DecimalField(max_digits=5, decimal_places=1)
    meaning = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["-min_percent"]
        constraints = [
            models.UniqueConstraint(fields=["scale", "min_percent"], name="band_start_unique"),
            models.UniqueConstraint(fields=["scale", "grade"], name="band_grade_unique"),
            models.CheckConstraint(
                name="band_start_0_to_100", condition=Q(min_percent__gte=0, min_percent__lte=100)
            ),
        ]

    def __str__(self):
        return f"{self.grade} from {self.min_percent}"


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
    assessment_type = models.ForeignKey(
        AssessmentType, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    subject = models.CharField(max_length=80)
    score = models.DecimalField(max_digits=6, decimal_places=1)
    max_score = models.DecimalField(max_digits=6, decimal_places=1, default=100)
    # The grade is worked out by the server from the scale that was active when the result was
    # recorded, and stored with it (with the scale used), so it never changes later (D-140).
    grade = models.CharField(max_length=20, blank=True)
    grade_scale = models.ForeignKey(
        GradeScale, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    remarks = models.CharField(max_length=500, blank=True)
    corrects = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT)
    author = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-year", "-term", "subject", "-created_at"]
        constraints = [
            models.CheckConstraint(
                name="assessment_score_within_max",
                condition=Q(score__gte=0) & Q(score__lte=models.F("max_score")),
            ),
            models.CheckConstraint(
                name="assessment_max_1_to_1000", condition=Q(max_score__gte=1, max_score__lte=1000)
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
