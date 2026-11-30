"""Synchronisation tables (SCHEMA 8A). Online-only: none of these is sent to a device as data.

``Change`` and ``Event`` are append-only (database triggers, migration 0002, and no UPDATE or
DELETE for the application role). ``Mutation`` keeps what happened to every change a device
sent, so a resent change gets its stored answer and is never applied twice.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

ONLINE_ONLY = {
    "offline_read": False,
    "offline_write": False,
    "conflict": "SERVER_WINS",
    "classification": "CONFIDENTIAL",
}

CLASSIFICATIONS = ("NORMAL", "INTERNAL", "CONFIDENTIAL", "CHILD_SENSITIVE")
CONFLICT_STATES = (
    "OPEN",
    "RESOLVED_SERVER",
    "RESOLVED_MINE",
    "RESOLVED_EDITED",
    "DISCARDED",
)
OUTCOMES = ("APPLIED", "MERGED", "CONFLICT", "REJECTED", "REQUIRES_ONLINE", "QUARANTINED")


class Change(models.Model):
    """The change log. Holds no record content: only which record changed and to what version.

    Content is read from the live row at pull time and filtered by the requester's current
    permissions. The sequence number is the pull cursor; appending takes a transaction-level
    advisory lock so the order of numbers is the order of commits.
    """

    SYNC_POLICY = ONLINE_ONLY

    seq = models.BigAutoField(primary_key=True)
    entity_type = models.CharField(max_length=60)
    entity_id = models.UUIDField()
    operation = models.CharField(max_length=10)
    version = models.PositiveIntegerField()
    department_id = models.UUIDField(null=True, blank=True)
    classification = models.CharField(max_length=16)
    # Names of the fields that changed, when known (a save with update_fields). None = unknown,
    # which a conflict check treats as "everything may have changed".
    fields = models.JSONField(null=True, blank=True)
    changed_at = models.DateTimeField(default=timezone.now)
    changed_by = models.UUIDField(null=True, blank=True)
    source_device_id = models.UUIDField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["entity_type", "entity_id"], name="sync_change_entity_idx"),
            models.Index(fields=["changed_at"], name="sync_change_time_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(operation__in=["UPSERT", "TOMBSTONE"]), name="sync_change_op_valid"
            ),
            models.CheckConstraint(
                condition=Q(classification__in=CLASSIFICATIONS), name="sync_change_class_valid"
            ),
        ]

    def __str__(self):
        return f"{self.entity_type} {self.entity_id} v{self.version}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("The change log cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("The change log cannot be deleted.")


class DeviceCursor(models.Model):
    """Per device: how many pulls it has been given. The cursor carries this number, and a
    later request proves the device received the earlier answer."""

    SYNC_POLICY = ONLINE_ONLY

    device = models.OneToOneField(
        "devices.Device", primary_key=True, on_delete=models.CASCADE, related_name="+"
    )
    epoch = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"Pulls for {self.device_id}"


class Delivered(models.Model):
    """What this device has been sent, at which version. Rows stay unconfirmed until the
    device's next request shows it received them, so a lost response is simply re-sent."""

    SYNC_POLICY = ONLINE_ONLY

    id = models.BigAutoField(primary_key=True)
    device = models.ForeignKey("devices.Device", on_delete=models.CASCADE, related_name="+")
    entity_type = models.CharField(max_length=60)
    entity_id = models.UUIDField()
    version = models.PositiveIntegerField()
    epoch = models.PositiveIntegerField()
    confirmed = models.BooleanField(default=False)
    purging = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["device", "entity_type", "entity_id"], name="sync_delivered_once"
            )
        ]

    def __str__(self):
        return f"{self.entity_type} {self.entity_id} to {self.device_id}"


class Mutation(models.Model):
    SYNC_POLICY = ONLINE_ONLY

    class Op(models.TextChoices):
        CREATE = "CREATE"
        UPDATE = "UPDATE"
        ARCHIVE = "ARCHIVE"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    # Null only for a conflict resolution made from a signed-in browser that is not a device.
    device = models.ForeignKey(
        "devices.Device", null=True, on_delete=models.PROTECT, related_name="mutations"
    )
    mutation_id = models.UUIDField()
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    entity_type = models.CharField(max_length=60)
    entity_id = models.UUIDField(null=True, blank=True)
    operation = models.CharField(max_length=10)
    base_version = models.PositiveIntegerField(null=True, blank=True)
    changed_fields = models.JSONField(default=dict)
    status = models.CharField(max_length=16)
    result_version = models.PositiveIntegerField(null=True, blank=True)
    reason_code = models.CharField(max_length=40, blank=True)
    reason_detail = models.CharField(max_length=400, blank=True)
    client_created_at = models.DateTimeField(null=True, blank=True)  # informational only
    received_at = models.DateTimeField(default=timezone.now)
    applied_at = models.DateTimeField(null=True, blank=True)
    request_id = models.CharField(max_length=64, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["device", "mutation_id"], name="sync_mutation_once"),
            models.UniqueConstraint(
                fields=["user", "mutation_id"],
                condition=Q(device__isnull=True),
                name="sync_mutation_once_no_device",
            ),
            models.CheckConstraint(
                condition=Q(status__in=OUTCOMES), name="sync_mutation_status_valid"
            ),
        ]
        indexes = [
            models.Index(fields=["user", "received_at"], name="sync_mut_user_idx"),
            models.Index(fields=["status"], name="sync_mut_status_idx"),
            models.Index(fields=["entity_type", "entity_id"], name="sync_mut_entity_idx"),
        ]

    def __str__(self):
        return f"{self.operation} {self.entity_type} ({self.status})"


class Conflict(models.Model):
    SYNC_POLICY = ONLINE_ONLY

    class State(models.TextChoices):
        OPEN = "OPEN", "Needs a decision"
        RESOLVED_SERVER = "RESOLVED_SERVER", "Kept the server version"
        RESOLVED_MINE = "RESOLVED_MINE", "Applied my change"
        RESOLVED_EDITED = "RESOLVED_EDITED", "Applied an edited change"
        DISCARDED = "DISCARDED", "Discarded"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    mutation = models.OneToOneField(Mutation, on_delete=models.PROTECT, related_name="conflict")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    entity_type = models.CharField(max_length=60)
    entity_id = models.UUIDField()
    base_version = models.PositiveIntegerField(null=True, blank=True)
    server_version = models.PositiveIntegerField()
    server_snapshot = models.JSONField(default=dict)
    proposed_changes = models.JSONField(default=dict)
    reason = models.CharField(max_length=400, blank=True)
    status = models.CharField(max_length=16, choices=State.choices, default=State.OPEN)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_mutation_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=CONFLICT_STATES), name="sync_conflict_status_valid"
            )
        ]
        indexes = [models.Index(fields=["user", "status"], name="sync_conflict_user_idx")]

    def __str__(self):
        return f"Conflict on {self.entity_type} {self.entity_id}"


class Event(models.Model):
    """Synchronisation history. Append-only, like the audit log."""

    SYNC_POLICY = ONLINE_ONLY

    id = models.BigAutoField(primary_key=True)
    occurred_at = models.DateTimeField(default=timezone.now)
    user_id = models.UUIDField(null=True, blank=True)
    device_id = models.UUIDField(null=True, blank=True)
    direction = models.CharField(max_length=4)
    sent_count = models.PositiveIntegerField(default=0)
    purged_count = models.PositiveIntegerField(default=0)
    applied_count = models.PositiveIntegerField(default=0)
    merged_count = models.PositiveIntegerField(default=0)
    conflict_count = models.PositiveIntegerField(default=0)
    rejected_count = models.PositiveIntegerField(default=0)
    requires_online_count = models.PositiveIntegerField(default=0)
    quarantined_count = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=40, blank=True)
    error_message = models.CharField(max_length=400, blank=True)
    duration_ms = models.PositiveIntegerField(default=0)
    client_app_version = models.CharField(max_length=40, blank=True)
    protocol_version = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=Q(direction__in=["PULL", "PUSH"]), name="sync_event_direction_valid"
            )
        ]
        indexes = [
            models.Index(fields=["user_id", "occurred_at"], name="sync_event_user_idx"),
            models.Index(fields=["device_id", "occurred_at"], name="sync_event_device_idx"),
        ]

    def __str__(self):
        return f"{self.direction} by {self.user_id}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise RuntimeError("The synchronisation history cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise RuntimeError("The synchronisation history cannot be deleted.")
