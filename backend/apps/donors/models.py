"""Donor management (Phase Two, Slice 19). Donor records are CONFIDENTIAL and online-only.
Money is never a donor-module fact on its own: a contribution is only CONFIRMED when the
Finance income it is linked to has been independently verified and posted (D-172)."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ONLINE_ONLY

User = settings.AUTH_USER_MODEL
DONORS_POLICY = {**ONLINE_ONLY, "classification": "CONFIDENTIAL"}


class DonorsSequence(models.Model):  # noqa: DJ008
    SYNC_POLICY = DONORS_POLICY
    key = models.CharField(max_length=20, primary_key=True)
    last_value = models.PositiveIntegerField(default=0)


class Donor(models.Model):
    SYNC_POLICY = DONORS_POLICY

    class Kind(models.TextChoices):
        INDIVIDUAL = "INDIVIDUAL", "Individual"
        ORGANISATION = "ORGANISATION", "Organisation"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=20, unique=True)
    kind = models.CharField(max_length=14, choices=Kind.choices)
    name = models.CharField(max_length=160)
    contact_person = models.CharField(max_length=160, blank=True)
    email = models.CharField(max_length=160, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    country = models.CharField(max_length=80, blank=True)
    address = models.CharField(max_length=300, blank=True)
    notes = models.CharField(max_length=1000, blank=True)
    consent_to_contact = models.BooleanField(default=False)
    consent_recorded_on = models.DateField(null=True, blank=True)
    prefers_anonymity = models.BooleanField(default=False)
    is_archived = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.number


class Pledge(models.Model):  # noqa: DJ008
    SYNC_POLICY = DONORS_POLICY

    class Status(models.TextChoices):
        OPEN = "OPEN", "Open"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=24, unique=True)
    donor = models.ForeignKey(Donor, on_delete=models.PROTECT, related_name="pledges")
    amount_tzs = models.BigIntegerField()
    pledged_on = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    restricted = models.BooleanField(default=False)
    designated_purpose = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    cancel_reason = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-pledged_on"]
        constraints = [
            models.CheckConstraint(name="pledge_amount_positive", condition=Q(amount_tzs__gt=0))
        ]


class Contribution(models.Model):  # noqa: DJ008
    """A gift the donor officer has recorded. It becomes official only when the linked income
    is verified and posted by Finance."""

    SYNC_POLICY = DONORS_POLICY

    class Status(models.TextChoices):
        RECORDED = "RECORDED", "Recorded, waiting for Finance"
        AWAITING = "AWAITING", "Income sent for verification"
        CONFIRMED = "CONFIRMED", "Confirmed in Finance"
        VOIDED = "VOIDED", "Voided"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=24, unique=True)
    donor = models.ForeignKey(Donor, on_delete=models.PROTECT, related_name="contributions")
    pledge = models.ForeignKey(
        Pledge, null=True, blank=True, on_delete=models.PROTECT, related_name="contributions"
    )
    amount_tzs = models.BigIntegerField()
    received_on = models.DateField()
    method = models.CharField(max_length=60, blank=True)
    restricted = models.BooleanField(default=False)
    designated_purpose = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.RECORDED)
    income_request = models.UUIDField(null=True, blank=True)
    ledger_entry_number = models.CharField(max_length=30, blank=True)
    void_reason = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-received_on", "-created_at"]
        constraints = [
            models.CheckConstraint(
                name="contribution_amount_positive", condition=Q(amount_tzs__gt=0)
            )
        ]


class Communication(models.Model):  # noqa: DJ008
    """Log of thanks, receipts, reports and appeals. Never edited or deleted."""

    SYNC_POLICY = DONORS_POLICY

    class Kind(models.TextChoices):
        THANK_YOU = "THANK_YOU", "Thank-you"
        RECEIPT = "RECEIPT", "Receipt"
        IMPACT_REPORT = "IMPACT_REPORT", "Impact report"
        APPEAL = "APPEAL", "Appeal"
        OTHER = "OTHER", "Other"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    donor = models.ForeignKey(Donor, on_delete=models.PROTECT, related_name="communications")
    contribution = models.ForeignKey(
        Contribution, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    kind = models.CharField(max_length=14, choices=Kind.choices)
    channel = models.CharField(max_length=10)
    sent_on = models.DateField()
    summary = models.CharField(max_length=500)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-sent_on", "-created_at"]
