"""Device registry (Slice 8). Online-only: devices are administered on the server.

Sync policy: none of these tables is synchronised to devices (CLAUDE.md rule 16).
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ONLINE_ONLY


class Device(models.Model):
    class Type(models.TextChoices):
        COMPUTER = "COMPUTER", "Computer"
        TABLET = "TABLET", "Tablet"
        SMARTPHONE = "SMARTPHONE", "Smartphone"

    class Status(models.TextChoices):
        PENDING_ENROLMENT = "PENDING_ENROLMENT", "Waiting to be enrolled"
        ACTIVE = "ACTIVE", "Active"
        SUSPENDED = "SUSPENDED", "Suspended"
        REVOKED = "REVOKED", "Revoked"
        EXPIRED = "EXPIRED", "Lease expired"

    class Trust(models.TextChoices):
        STANDARD = "STANDARD", "Standard"
        TRUSTED = "TRUSTED", "Trusted"

    SYNC_POLICY = "online_only"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120)
    device_type = models.CharField(max_length=12, choices=Type.choices)
    assigned_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="devices",
    )
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING_ENROLMENT
    )
    trust_level = models.CharField(max_length=10, choices=Trust.choices, default=Trust.STANDARD)
    # Base64 SPKI of an ECDSA P-256 key. The private half is non-extractable on the device.
    public_key = models.TextField(blank=True)
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    registered_at = models.DateTimeField(auto_now_add=True)
    enrolled_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    lease_expires_at = models.DateTimeField(null=True, blank=True)
    suspended_at = models.DateTimeField(null=True, blank=True)
    suspended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    revoke_reason = models.CharField(max_length=300, blank=True)
    wipe_acknowledged_at = models.DateTimeField(null=True, blank=True)
    # Reactivation needs an identity check by an Administrator (D-085 #1); the note is kept.
    last_identity_check = models.CharField(max_length=300, blank=True)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["status"], name="device_status_idx"),
            models.Index(fields=["assigned_user"], name="device_user_idx"),
            models.Index(fields=["lease_expires_at"], name="device_lease_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(device_type__in=["COMPUTER", "TABLET", "SMARTPHONE"]),
                name="device_type_valid",
            ),
            models.CheckConstraint(
                condition=Q(
                    status__in=["PENDING_ENROLMENT", "ACTIVE", "SUSPENDED", "REVOKED", "EXPIRED"]
                ),
                name="device_status_valid",
            ),
            models.CheckConstraint(
                # Only a device that never enrolled (pending or revoked first) has no key.
                condition=Q(status__in=["PENDING_ENROLMENT", "REVOKED"]) | ~Q(public_key=""),
                name="device_enrolled_has_key",
            ),
        ]

    def __str__(self):
        return self.name


class DeviceEnrolmentCode(models.Model):
    """One-time code shown once to the administrator; only its hash is stored."""

    SYNC_POLICY = ONLINE_ONLY

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="codes")
    code_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Enrolment code for {self.device_id}"


class DeviceChallenge(models.Model):
    """A server nonce the device signs to prove it holds its private key. Single use."""

    SYNC_POLICY = ONLINE_ONLY

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device_id = models.UUIDField(db_index=True)  # no FK: unknown ids get a challenge too
    nonce = models.CharField(max_length=64)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Challenge for {self.device_id}"


class QuarantinedChange(models.Model):
    """A change a blocked device tried to send. Held, never applied automatically.

    An independent reviewer accepts or discards it. Accepting applies it through the same checks
    as any push (Slice 11); if it cannot be applied it stays held.
    """

    class Review(models.TextChoices):
        PENDING = "PENDING", "Waiting for review"
        ACCEPTED = "ACCEPTED", "Accepted"
        DISCARDED = "DISCARDED", "Discarded"

    SYNC_POLICY = "online_only"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    device = models.ForeignKey(Device, on_delete=models.PROTECT, related_name="quarantined")
    mutation_id = models.UUIDField()
    entity_type = models.CharField(max_length=100)
    entity_id = models.CharField(max_length=100, blank=True)
    operation = models.CharField(max_length=20)
    payload = models.JSONField(default=dict)
    device_status_at_receipt = models.CharField(max_length=20)
    client_created_at = models.DateTimeField(null=True, blank=True)  # informational only
    received_at = models.DateTimeField(auto_now_add=True)
    review_status = models.CharField(max_length=10, choices=Review.choices, default=Review.PENDING)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)
    review_note = models.CharField(max_length=500, blank=True)
    # Set when an accepted change was applied to the record (Slice 11).
    applied_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["device", "mutation_id"], name="quarantine_once"),
            models.CheckConstraint(
                condition=Q(review_status__in=["PENDING", "ACCEPTED", "DISCARDED"]),
                name="quarantine_review_valid",
            ),
        ]
        indexes = [models.Index(fields=["review_status", "received_at"], name="quar_review_idx")]

    def __str__(self):
        return f"{self.entity_type} {self.operation} from {self.device_id}"
