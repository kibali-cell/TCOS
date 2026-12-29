"""Procurement (Phase Two, Slice 18): suppliers, purchase requisitions (approved in the
Approval Centre), purchase orders and goods received notes."""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import ONLINE_ONLY

User = settings.AUTH_USER_MODEL
PROCUREMENT_POLICY = {**ONLINE_ONLY, "classification": "CONFIDENTIAL"}


class ProcurementSequence(models.Model):
    SYNC_POLICY = PROCUREMENT_POLICY
    key = models.CharField(max_length=24, primary_key=True)
    last_value = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.key


class Supplier(models.Model):
    SYNC_POLICY = PROCUREMENT_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    contact_person = models.CharField(max_length=120, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.CharField(max_length=160, blank=True)
    address = models.CharField(max_length=300, blank=True)
    tin = models.CharField(max_length=30, blank=True)  # tax identification number
    notes = models.CharField(max_length=300, blank=True)
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                models.functions.Lower("name"), name="procurement_supplier_name_unique_ci"
            )
        ]

    def __str__(self):
        return self.name


class Requisition(models.Model):
    SYNC_POLICY = PROCUREMENT_POLICY

    class Status(models.TextChoices):
        PENDING = "PENDING", "Waiting for approval"
        APPROVED = "APPROVED", "Approved"
        REJECTED = "REJECTED", "Not approved"
        CANCELLED = "CANCELLED", "Cancelled"
        ORDERED = "ORDERED", "Ordered"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=24, unique=True)
    department = models.ForeignKey(
        "organisation.Department", on_delete=models.PROTECT, related_name="+"
    )
    requested_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    needed_by = models.DateField(null=True, blank=True)
    justification = models.CharField(max_length=500)
    estimated_total_tzs = models.BigIntegerField()
    # A higher ceiling approved through the Approval Centre when an order would exceed the
    # 10% tolerance (D-167).
    approved_ceiling_tzs = models.BigIntegerField(null=True, blank=True)
    # Emergency or sole-source purchase approved without the normal quotations (D-168).
    quotation_exception = models.BooleanField(default=False)
    quotation_exception_reason = models.CharField(max_length=500, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    request = models.ForeignKey(
        "approvals.ApprovalRequest", null=True, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                name="requisition_total_positive", condition=Q(estimated_total_tzs__gt=0)
            )
        ]

    def __str__(self):
        return self.number


class RequisitionLine(models.Model):
    SYNC_POLICY = PROCUREMENT_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requisition = models.ForeignKey(Requisition, on_delete=models.PROTECT, related_name="lines")
    item = models.ForeignKey(
        "stores.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    description = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    unit = models.CharField(max_length=20)
    estimated_unit_cost_tzs = models.BigIntegerField()

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(name="reqline_quantity_positive", condition=Q(quantity__gt=0)),
            models.CheckConstraint(
                name="reqline_cost_not_negative", condition=Q(estimated_unit_cost_tzs__gte=0)
            ),
        ]

    def __str__(self):
        return self.description


class Quotation(models.Model):
    """A supplier's price for a requisition. Written quotations need the document attached."""

    SYNC_POLICY = PROCUREMENT_POLICY

    class Kind(models.TextChoices):
        WRITTEN = "WRITTEN", "Written quotation"
        MARKET_CHECK = "MARKET_CHECK", "Documented market-price check"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    requisition = models.ForeignKey(
        Requisition, on_delete=models.PROTECT, related_name="quotations"
    )
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=14, choices=Kind.choices, default=Kind.WRITTEN)
    amount_tzs = models.BigIntegerField()
    quoted_on = models.DateField()
    note = models.CharField(max_length=300, blank=True)
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["amount_tzs"]
        constraints = [
            models.CheckConstraint(name="quotation_amount_positive", condition=Q(amount_tzs__gt=0)),
            models.UniqueConstraint(
                fields=["requisition", "supplier"], name="quotation_one_per_supplier"
            ),
        ]

    def __str__(self):
        return f"quotation {self.pk}"


class PurchaseOrder(models.Model):
    SYNC_POLICY = PROCUREMENT_POLICY

    class Status(models.TextChoices):
        ISSUED = "ISSUED", "Issued"
        PARTLY = "PARTLY_RECEIVED", "Partly received"
        RECEIVED = "RECEIVED", "Fully received"
        CANCELLED = "CANCELLED", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=24, unique=True)
    requisition = models.OneToOneField(Requisition, on_delete=models.PROTECT, related_name="order")
    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="+")
    expected_date = models.DateField(null=True, blank=True)
    total_tzs = models.BigIntegerField()
    selection_note = models.CharField(max_length=300, blank=True)  # why not the lowest quotation
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.ISSUED)
    issued_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number


class OrderLine(models.Model):
    SYNC_POLICY = PROCUREMENT_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="lines")
    requisition_line = models.OneToOneField(
        RequisitionLine, on_delete=models.PROTECT, related_name="+"
    )
    item = models.ForeignKey(
        "stores.Item", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    description = models.CharField(max_length=200)
    quantity = models.PositiveIntegerField()
    unit = models.CharField(max_length=20)
    unit_cost_tzs = models.BigIntegerField()
    quantity_received = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                name="orderline_received_within_ordered",
                condition=Q(quantity_received__lte=models.F("quantity")),
            ),
        ]

    def __str__(self):
        return self.description


class GoodsReceipt(models.Model):
    """Goods received note. Never deleted (trigger)."""

    SYNC_POLICY = PROCUREMENT_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=24, unique=True)
    order = models.ForeignKey(PurchaseOrder, on_delete=models.PROTECT, related_name="receipts")
    delivery_note = models.CharField(max_length=80, blank=True)
    # The Storekeeper's report of short, damaged or wrong goods (D-170). Empty means none.
    discrepancy_note = models.CharField(max_length=500, blank=True)
    received_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.number


class ReceiptLine(models.Model):
    SYNC_POLICY = PROCUREMENT_POLICY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    receipt = models.ForeignKey(GoodsReceipt, on_delete=models.PROTECT, related_name="lines")
    order_line = models.ForeignKey(OrderLine, on_delete=models.PROTECT, related_name="+")
    quantity = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                name="receiptline_quantity_positive", condition=Q(quantity__gt=0)
            )
        ]

    def __str__(self):
        return f"{self.receipt_id}:{self.order_line_id}"
