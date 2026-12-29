from rest_framework import serializers

from apps.core import documents as store

from . import services
from .models import Account, Category


class AccountInput(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    kind = serializers.ChoiceField(choices=[c for c, _ in Account.Kind.choices])
    opening_balance_tzs = serializers.IntegerField(min_value=0, required=False, default=0)
    opening_date = serializers.DateField()


class AccountActiveInput(serializers.Serializer):
    is_active = serializers.BooleanField()


class CategoryInput(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    kind = serializers.ChoiceField(choices=[c for c, _ in Category.Kind.choices])


class IncomeInput(serializers.Serializer):
    entry_date = serializers.DateField()
    account = serializers.UUIDField()
    category = serializers.UUIDField()
    amount_tzs = serializers.IntegerField()
    description = serializers.CharField(max_length=300)
    payee = serializers.CharField(max_length=160, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True)
    contribution = serializers.UUIDField(required=False, allow_null=True)  # D-172


class PaymentInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["EXPENSE", "TRANSFER"])
    entry_date = serializers.DateField()
    account = serializers.UUIDField()
    to_account = serializers.UUIDField(required=False, allow_null=True)
    category = serializers.UUIDField(required=False, allow_null=True)
    amount_tzs = serializers.IntegerField()
    description = serializers.CharField(max_length=300)
    payee = serializers.CharField(max_length=160, required=False, allow_blank=True)
    reference = serializers.CharField(max_length=80, required=False, allow_blank=True)
    out_of_budget = serializers.BooleanField(required=False, default=False)
    budget_note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    # D-169: an expense is either for a purchase order or says why it is not a purchase.
    purchase_order = serializers.UUIDField(required=False, allow_null=True)
    non_procurement_reason = serializers.ChoiceField(
        choices=["PAYROLL", "UTILITIES", "STATUTORY", "REFUND", "OTHER"],
        required=False,
        allow_blank=True,
    )
    non_procurement_note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    project = serializers.UUIDField(required=False, allow_null=True)
    exception_type = serializers.ChoiceField(
        choices=["ADVANCE", "DEPOSIT", "SERVICE", "PARTIAL_DELIVERY", "DISCREPANCY"],
        required=False,
        allow_blank=True,
    )
    exception_reason = serializers.CharField(max_length=500, required=False, allow_blank=True)


class ReverseInput(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


def _name(user):
    return user.full_name if user else None


def account(a) -> dict:
    return {
        "id": str(a.pk),
        "name": a.name,
        "kind": a.kind,
        "kind_label": a.get_kind_display(),
        "opening_balance_tzs": a.opening_balance_tzs,
        "opening_date": a.opening_date.isoformat(),
        "balance_tzs": services.balance(a),
        "is_active": a.is_active,
    }


def category(c) -> dict:
    return {"id": str(c.pk), "name": c.name, "kind": c.kind, "is_active": c.is_active}


def entry(e, user=None) -> dict:
    data = {
        "id": str(e.pk),
        "number": e.number,
        "entry_date": e.entry_date.isoformat(),
        "kind": e.kind,
        "kind_label": e.get_kind_display(),
        "amount_tzs": e.amount_tzs,
        "account": e.account.name,
        "to_account": e.to_account.name if e.to_account else None,
        "category": e.category.name if e.category else None,
        "description": e.description,
        "payee": e.payee,
        "reference": e.reference,
        "reverses": e.reverses.number if e.reverses_id else None,
        "is_reversed": hasattr(e, "reversed_by"),
        "recorded_by": _name(e.recorded_by),
        "approved_by": _name(e.approved_by),
        "request_id": str(e.request_id) if e.request_id else None,
        "purchase_order": str(e.purchase_order) if e.purchase_order else None,
        "project": str(e.project) if e.project else None,
    }
    if user is not None:
        data["attachments"] = [
            store.payload(d, user) for d in store.list_for(user, "ledger_entry", e.pk)
        ]
        data["can_attach_files"] = store.PARENTS["ledger_entry"].can_attach(user, e.pk)
    return data


def pending(r) -> dict:
    return {
        "request_id": str(r.pk),
        "request_number": r.request_number,
        "status": r.status,
        "title": r.title,
        "amount_tzs": r.amount_tzs,
        "risk_level": r.risk_level,
        "what": r.payload.get("what"),
        "requested_by": _name(r.requester),
    }
