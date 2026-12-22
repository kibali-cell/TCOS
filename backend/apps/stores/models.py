"""Stores and inventory (Phase Two, Slice 18). Stock is the sum of an append-only movement
ledger; there is no editable "quantity on hand" field to drift from the history."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ONLINE_ONLY

User = settings.AUTH_USER_MODEL
STORES_POLICY = {**ONLINE_ONLY, "classification": "INTERNAL"}


class StoresSequence(models.Model):
    SYNC_POLICY = STORES_POLICY
    key = models.CharField(max_length=20, primary_key=True)
    last_value = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.key


class Item(models.Model):
    SYNC_POLICY = STORES_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    code = models.CharField(max_length=20, unique=True)
    name = models.CharField(max_length=120)
    unit = models.CharField(max_length=20)  # e.g. kg, litre, piece, bag
    category = models.CharField(max_length=60, blank=True)
    reorder_level = models.PositiveIntegerField(default=0)
    is_archived = models.BooleanField(default=False)
    created_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                models.functions.Lower("name"), name="stores_item_name_unique_ci"
            )
        ]

    def __str__(self):
        return self.code


class StockMovement(models.Model):
    """Append-only (database trigger). `quantity` is signed: receipts and returns add, issues
    subtract, an adjustment does either."""

    SYNC_POLICY = STORES_POLICY

    class Kind(models.TextChoices):
        RECEIPT = "RECEIPT", "Received"
        ISSUE = "ISSUE", "Issued"
        RETURN = "RETURN", "Returned to stores"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment (approved)"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=24, unique=True)
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="movements")
    kind = models.CharField(max_length=12, choices=Kind.choices)
    quantity = models.IntegerField()
    department = models.ForeignKey(
        "organisation.Department", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    reference = models.CharField(max_length=80, blank=True)  # order or receipt number
    reason = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(name="stock_quantity_nonzero", condition=~Q(quantity=0)),
            models.CheckConstraint(
                name="stock_sign_matches_kind",
                condition=(
                    Q(kind__in=["RECEIPT", "RETURN"], quantity__gt=0)
                    | Q(kind="ISSUE", quantity__lt=0)
                    | Q(kind="ADJUSTMENT")
                ),
            ),
        ]

    def __str__(self):
        return self.number
