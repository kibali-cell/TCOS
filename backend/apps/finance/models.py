"""Finance (Phase Two, Slice 16): accounts, categories and an append-only ledger.

All amounts are whole Tanzanian shillings (no fractions, no floating point). The ledger is
append-only at database level (migration 0002): an entry is never changed or deleted, and a
mistake is undone by a reversal entry that points at the original. Money going out (expenses,
transfers) and reversals are posted only by an approved Approval Centre request.
"""

import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import ONLINE_ONLY

User = settings.AUTH_USER_MODEL

# Financial records are confidential but are not child data: online only for now (offline
# financial entry arrives as pending, later; CLAUDE.md rule 14).
FINANCE_POLICY = {**ONLINE_ONLY, "classification": "CONFIDENTIAL"}


class LedgerSequence(models.Model):
    SYNC_POLICY = FINANCE_POLICY
    key = models.CharField(max_length=20, primary_key=True)
    last_value = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.key


class Account(models.Model):
    """A place money is held: cash box, bank account, mobile-money wallet."""

    SYNC_POLICY = FINANCE_POLICY

    class Kind(models.TextChoices):
        CASH = "CASH", "Cash"
        BANK = "BANK", "Bank account"
        MOBILE = "MOBILE", "Mobile money"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=120, unique=True)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    opening_balance_tzs = models.BigIntegerField(default=0)
    opening_date = models.DateField()
    is_active = models.BooleanField(default=True)
    created_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                name="account_opening_not_negative", condition=Q(opening_balance_tzs__gte=0)
            ),
        ]

    def __str__(self):
        return self.name


class Category(models.Model):
    """What money was for. Configurable; the starting list is only a convenience."""

    SYNC_POLICY = FINANCE_POLICY

    class Kind(models.TextChoices):
        INCOME = "INCOME", "Income"
        EXPENSE = "EXPENSE", "Expense"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=80)
    kind = models.CharField(max_length=8, choices=Kind.choices)
    # Marks spending the TZS policy may treat as always high risk (payroll, write-offs...).
    risk_kind = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["kind", "name"]
        constraints = [
            models.UniqueConstraint(fields=["name", "kind"], name="category_name_kind_unique"),
        ]

    def __str__(self):
        return f"{self.name} ({self.kind})"


class LedgerEntry(models.Model):
    SYNC_POLICY = FINANCE_POLICY

    class Kind(models.TextChoices):
        INCOME = "INCOME", "Income"
        EXPENSE = "EXPENSE", "Expense"
        TRANSFER = "TRANSFER", "Transfer between accounts"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    number = models.CharField(max_length=20, unique=True)
    entry_date = models.DateField()
    kind = models.CharField(max_length=8, choices=Kind.choices)
    amount_tzs = models.BigIntegerField()
    account = models.ForeignKey(Account, on_delete=models.PROTECT, related_name="entries")
    to_account = models.ForeignKey(
        Account, null=True, blank=True, on_delete=models.PROTECT, related_name="incoming"
    )
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT)
    description = models.CharField(max_length=300)
    payee = models.CharField(max_length=160, blank=True)  # who was paid / who paid
    reference = models.CharField(max_length=80, blank=True)  # receipt or invoice number
    # The purchase order this payment settles (D-169); a plain id, so finance does not depend
    # on the procurement app.
    purchase_order = models.UUIDField(null=True, blank=True, db_index=True)
    # The project this expense is charged to (D-182): a reporting tag, not a budget control.
    project = models.UUIDField(null=True, blank=True, db_index=True)
    reverses = models.OneToOneField(
        "self", null=True, blank=True, on_delete=models.PROTECT, related_name="reversed_by"
    )
    request = models.ForeignKey(
        "approvals.ApprovalRequest",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
    )
    recorded_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(User, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-entry_date", "-created_at"]
        indexes = [models.Index(fields=["account", "entry_date"], name="ledger_account_date")]
        constraints = [
            models.CheckConstraint(name="ledger_amount_positive", condition=Q(amount_tzs__gt=0)),
            models.CheckConstraint(
                name="ledger_transfer_shape",
                condition=(
                    Q(kind="TRANSFER", to_account__isnull=False, category__isnull=True)
                    & ~Q(to_account=F("account"))
                )
                | (Q(kind__in=["INCOME", "EXPENSE"], to_account__isnull=True)),
            ),
        ]

    def __str__(self):
        return self.number
