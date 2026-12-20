"""Child profiles and social welfare (Phase Two, Slice 13).

Everything here is CHILD_SENSITIVE (CLAUDE.md rules 7 and 16, D-H1): it lives only in the central
database, is never synchronised to a device, and is never sent to the browser's storage. Rows
are archived, never deleted. Case notes and safeguarding concerns are append-only; the database
refuses to change or remove them (migration 0002).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

# Like the "online only" policy, but classed as child-sensitive so a device never receives it.
CHILD_SENSITIVE_POLICY = {
    "offline_read": False,
    "offline_write": False,
    "conflict": "SERVER_WINS",
    "classification": "CHILD_SENSITIVE",
}

User = settings.AUTH_USER_MODEL


def _in(column, values):
    q = Q()
    for value in values:
        q |= Q(**{column: value})
    return q


class ChildSequence(models.Model):
    """Issues admission numbers (TCH-YYYY-NNNN) under a row lock."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    key = models.CharField(max_length=20, primary_key=True)
    last_value = models.PositiveIntegerField(default=0)

    def __str__(self):
        return str(self.pk)


class Child(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Status(models.TextChoices):
        PENDING_ADMISSION = "PENDING_ADMISSION", "Waiting for admission approval"
        RESIDENTIAL = "RESIDENTIAL", "Residential care"
        OUTREACH = "OUTREACH", "Outreach"
        REINTEGRATED = "REINTEGRATED", "Reintegrated with family"
        EXITED = "EXITED", "Exited"

    class Sex(models.TextChoices):
        FEMALE = "F", "Female"
        MALE = "M", "Male"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    admission_number = models.CharField(max_length=20, unique=True)
    first_name = models.CharField(max_length=80)
    last_name = models.CharField(max_length=80)
    date_of_birth = models.DateField()
    dob_estimated = models.BooleanField(default=False)
    sex = models.CharField(max_length=1, choices=Sex.choices)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING_ADMISSION
    )
    # Welfare tier: only people with social-welfare access see these.
    background = models.TextField(blank=True)
    admitted_on = models.DateField(null=True, blank=True)
    exited_on = models.DateField(null=True, blank=True)
    exit_reason = models.CharField(max_length=300, blank=True)

    version = models.PositiveIntegerField(default=1)
    is_archived = models.BooleanField(default=False)
    archived_at = models.DateTimeField(null=True, blank=True)
    archived_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)
    updated_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["last_name", "first_name"]
        constraints = [
            models.CheckConstraint(
                condition=_in(
                    "status",
                    ["PENDING_ADMISSION", "RESIDENTIAL", "OUTREACH", "REINTEGRATED", "EXITED"],
                ),
                name="child_status_valid",
            ),
            models.CheckConstraint(condition=_in("sex", ["F", "M"]), name="child_sex_valid"),
        ]
        indexes = [models.Index(fields=["status"], name="child_status_idx")]

    def __str__(self):
        return self.admission_number  # never the name: it ends up in logs

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}"


class Guardian(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="guardians")
    name = models.CharField(max_length=160)
    relationship = models.CharField(max_length=80)
    phone = models.CharField(max_length=40, blank=True)
    address = models.CharField(max_length=300, blank=True)
    is_primary = models.BooleanField(default=False)
    notes = models.CharField(max_length=500, blank=True)
    is_archived = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self):
        return str(self.pk)


class Placement(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Kind(models.TextChoices):
        RESIDENTIAL = "RESIDENTIAL", "Residential care"
        OUTREACH = "OUTREACH", "Outreach (stays with family)"
        FOSTER = "FOSTER", "Foster family"
        FAMILY = "FAMILY", "Returned to family"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="placements")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    place = models.CharField(max_length=200, blank=True)
    reason = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["-start_date", "-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")),
                name="placement_dates_ordered",
            )
        ]

    def __str__(self):
        return str(self.pk)


class CaseNote(models.Model):
    """One entry in a child's case record. Never edited or deleted (corrected by a new note)."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Level(models.TextChoices):
        STANDARD = "STANDARD", "Standard"
        RESTRICTED = "RESTRICTED", "Restricted (named people only)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="notes")
    level = models.CharField(max_length=12, choices=Level.choices, default=Level.STANDARD)
    category = models.CharField(max_length=40)
    text = models.TextField()
    corrects = models.ForeignKey(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="corrections"
    )
    author = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=_in("level", ["STANDARD", "RESTRICTED"]), name="note_level_valid"
            )
        ]
        indexes = [models.Index(fields=["child", "created_at"], name="note_child_idx")]

    def __str__(self):
        return str(self.pk)


class CarePlan(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        CLOSED = "CLOSED", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="plans")
    title = models.CharField(max_length=160)
    goals = models.TextField()
    start_date = models.DateField()
    review_due = models.DateField()
    status = models.CharField(max_length=6, choices=Status.choices, default=Status.OPEN)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["status", "review_due"]

    def __str__(self):
        return str(self.pk)


class CarePlanReview(models.Model):
    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    plan = models.ForeignKey(CarePlan, on_delete=models.PROTECT, related_name="reviews")
    reviewed_on = models.DateField()
    outcome = models.TextField()
    next_review = models.DateField(null=True, blank=True)
    reviewer = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reviewed_on", "-created_at"]

    def __str__(self):
        return str(self.pk)


class SafeguardingConcern(models.Model):
    """A concern about a child's safety. Visible only to the safeguarding lead, the person who
    raised it and people the lead has named for that child (RestrictedAccess)."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        UNDER_REVIEW = "UNDER_REVIEW", "Under review"
        CLOSED = "CLOSED", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.PROTECT, related_name="concerns")
    category = models.CharField(max_length=40)
    summary = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    reported_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    reported_at = models.DateTimeField(auto_now_add=True)
    closed_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    closed_at = models.DateTimeField(null=True, blank=True)
    outcome = models.TextField(blank=True)

    class Meta:
        ordering = ["-reported_at"]
        constraints = [
            models.CheckConstraint(
                condition=_in("status", ["OPEN", "UNDER_REVIEW", "CLOSED"]),
                name="concern_status_valid",
            )
        ]

    def __str__(self):
        return str(self.pk)


class ConcernUpdate(models.Model):
    """Append-only progress entry on a concern."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    concern = models.ForeignKey(
        SafeguardingConcern, on_delete=models.PROTECT, related_name="updates"
    )
    text = models.TextField()
    author = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return str(self.pk)


class RestrictedAccess(models.Model):
    """The safeguarding lead names who may see restricted notes and concerns for one child."""

    SYNC_POLICY = CHILD_SENSITIVE_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    child = models.ForeignKey(Child, on_delete=models.CASCADE, related_name="restricted_access")
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField(max_length=300)
    granted_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    granted_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        User, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["child", "user"],
                condition=Q(revoked_at__isnull=True),
                name="restricted_access_one_live",
            )
        ]

    def __str__(self):
        return str(self.pk)
