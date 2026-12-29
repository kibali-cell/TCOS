"""Project management (Phase Two, Slice 20). Projects hold plans, milestones and progress notes.
They never name children (only an estimated number of beneficiaries). Starting and closing a
project are decided in the Approval Centre (D-180)."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ONLINE_ONLY

User = settings.AUTH_USER_MODEL
PROJECTS_POLICY = {**ONLINE_ONLY, "classification": "INTERNAL"}


class ProjectsSequence(models.Model):  # noqa: DJ008
    SYNC_POLICY = PROJECTS_POLICY
    key = models.CharField(max_length=20, primary_key=True)
    last_value = models.PositiveIntegerField(default=0)


class Project(models.Model):  # noqa: DJ008
    SYNC_POLICY = PROJECTS_POLICY

    class Status(models.TextChoices):
        PLANNED = "PLANNED", "Planned"
        ACTIVE = "ACTIVE", "Active"
        ON_HOLD = "ON_HOLD", "On hold"
        COMPLETED = "COMPLETED", "Completed"
        TERMINATED = "TERMINATED", "Ended early"
        CANCELLED = "CANCELLED", "Cancelled before starting"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=20, unique=True)
    title = models.CharField(max_length=160)
    objective = models.CharField(max_length=1000)
    department = models.ForeignKey(
        "organisation.Department",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    manager = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PLANNED)
    planned_start = models.DateField()
    planned_end = models.DateField()
    actual_start = models.DateField(null=True, blank=True)
    closed_on = models.DateField(null=True, blank=True)
    # Planning figures only. Nothing stops spending above the budget until fund accounting
    # and budget controls exist (D-179).
    budget_tzs = models.BigIntegerField(null=True, blank=True)
    beneficiary_estimate = models.PositiveIntegerField(null=True, blank=True)
    closing_note = models.CharField(max_length=1000, blank=True)
    approval_request = models.UUIDField(null=True, blank=True)  # open start/closure request
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                name="project_dates_ordered",
                condition=Q(planned_end__gte=models.F("planned_start")),
            ),
            models.CheckConstraint(
                name="project_budget_not_negative",
                condition=Q(budget_tzs__isnull=True) | Q(budget_tzs__gte=0),
            ),
        ]


class Milestone(models.Model):  # noqa: DJ008
    SYNC_POLICY = PROJECTS_POLICY

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        DONE = "DONE", "Done"
        DROPPED = "DROPPED", "Dropped"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="milestones")
    title = models.CharField(max_length=160)
    due_date = models.DateField()
    status = models.CharField(max_length=8, choices=Status.choices, default=Status.PENDING)
    completed_on = models.DateField(null=True, blank=True)
    note = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["due_date", "created_at"]


class ProgressNote(models.Model):  # noqa: DJ008
    """Append-only progress log."""

    SYNC_POLICY = PROJECTS_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.PROTECT, related_name="notes")
    text = models.CharField(max_length=1000)
    percent_complete = models.PositiveSmallIntegerField(null=True, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                name="note_percent_range",
                condition=Q(percent_complete__isnull=True) | Q(percent_complete__lte=100),
            )
        ]
