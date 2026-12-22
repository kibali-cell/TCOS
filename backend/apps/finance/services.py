"""All finance changes go through here, audited in the same transaction.

Rules (D-141 to D-145):
* money coming in is recorded directly by the Finance Officer, and is audited;
* money going out, transfers and reversals are only requests until an approved Approval Centre
  request posts them (the requester can never approve their own);
* the ledger is never edited: a mistake is undone by an approved reversal;
* an account can never go below zero;
* amounts are whole shillings; the server decides every number and balance.
"""

import csv
import io
from datetime import date

from django.db import transaction
from django.db.models import Case, F, Q, Sum, When
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.approvals import services as approvals
from apps.approvals.models import FINANCE_PAYMENT, OPEN_STATUSES, ApprovalRequest
from apps.audit import events
from apps.audit.service import record as audit
from apps.core.models import Document
from apps.rbac.permissions import can

from .models import Account, Category, LedgerEntry, LedgerSequence

MAX_AMOUNT = 10**13


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _need(user, action):
    if not can(user, "finance", action):
        raise PermissionDenied("You do not have permission to do this.")


def _clean(value, field, *, maximum=300, required=True):
    value = (value or "").strip()
    if required and not value:
        _invalid(field, "This is required.")
    if len(value) > maximum:
        _invalid(field, f"Keep this under {maximum} characters.")
    return value


def _amount(value):
    try:
        amount = int(value)
    except (TypeError, ValueError):
        _invalid("amount_tzs", "Enter a whole number of shillings.")
    if not (1 <= amount <= MAX_AMOUNT):
        _invalid("amount_tzs", "Enter an amount greater than zero.")
    return amount


def _log(event, actor, entry=None, object_type="finance.LedgerEntry", object_id=None, **meta):
    audit(
        event,
        actor=actor,
        object_type=object_type,
        object_id=object_id or (entry.pk if entry else ""),
        metadata=meta,
    )


# --- Balances ---------------------------------------------------------------------------------


def _effect(entries):
    """Sum of amounts where a reversal counts as the opposite."""
    total = entries.aggregate(
        total=Sum(Case(When(reverses__isnull=True, then=F("amount_tzs")), default=-F("amount_tzs")))
    )["total"]
    return total or 0


def balance(account) -> int:
    entries = LedgerEntry.objects
    return (
        account.opening_balance_tzs
        + _effect(entries.filter(account=account, kind="INCOME"))
        - _effect(entries.filter(account=account, kind="EXPENSE"))
        - _effect(entries.filter(account=account, kind="TRANSFER"))
        + _effect(entries.filter(to_account=account, kind="TRANSFER"))
    )


def _deltas(kind, reversing, account, to_account, amount):
    sign = -1 if reversing else 1
    if kind == "INCOME":
        return {account.pk: sign * amount}
    if kind == "EXPENSE":
        return {account.pk: -sign * amount}
    return {account.pk: -sign * amount, to_account.pk: sign * amount}


def _check_funds(deltas):
    """Lock the accounts, then refuse anything that would take one below zero."""
    accounts = Account.objects.select_for_update().filter(pk__in=deltas).order_by("pk")
    for account in accounts:
        if deltas[account.pk] < 0 and balance(account) + deltas[account.pk] < 0:
            _invalid(
                "amount_tzs",
                f"{account.name} does not have enough money for this "
                f"(it holds TZS {balance(account):,}).",
            )


def _next_number():
    key = f"TXN-{timezone.now().year}"
    LedgerSequence.objects.bulk_create([LedgerSequence(key=key)], ignore_conflicts=True)
    row = LedgerSequence.objects.select_for_update().get(key=key)
    row.last_value += 1
    row.save(update_fields=["last_value"])
    return f"{key}-{row.last_value:06d}"


# --- Setup: accounts and categories -----------------------------------------------------------


@transaction.atomic
def add_account(actor, data) -> Account:
    _need(actor, "EDIT")
    name = _clean(data["name"], "name", maximum=120)
    if Account.objects.filter(name__iexact=name).exists():
        _invalid("name", "An account with this name already exists.")
    opening = data.get("opening_balance_tzs", 0)
    if not (0 <= opening <= MAX_AMOUNT):
        _invalid("opening_balance_tzs", "Enter zero or more shillings.")
    if data["opening_date"] > date.today():
        _invalid("opening_date", "The opening date cannot be in the future.")
    account = Account.objects.create(
        name=name,
        kind=data["kind"],
        opening_balance_tzs=opening,
        opening_date=data["opening_date"],
        created_by=actor,
    )
    _log(
        events.FINANCE_ACCOUNT_CHANGED,
        actor,
        object_type="finance.Account",
        object_id=account.pk,
        action="account_created",
        opening_balance_tzs=opening,
    )
    return account


@transaction.atomic
def set_account_active(actor, account_id, active) -> Account:
    _need(actor, "EDIT")
    try:
        account = Account.objects.select_for_update().get(pk=account_id)
    except Account.DoesNotExist:
        raise NotFound() from None
    if not active and balance(account) != 0:
        _invalid("is_active", "Move the remaining money out before closing this account.")
    account.is_active = active
    account.save(update_fields=["is_active"])
    _log(
        events.FINANCE_ACCOUNT_CHANGED,
        actor,
        object_type="finance.Account",
        object_id=account.pk,
        action="activated" if active else "closed",
    )
    return account


@transaction.atomic
def add_category(actor, data) -> Category:
    _need(actor, "EDIT")
    name = _clean(data["name"], "name", maximum=80)
    if Category.objects.filter(name__iexact=name, kind=data["kind"]).exists():
        _invalid("name", "This category already exists.")
    category = Category.objects.create(name=name, kind=data["kind"])
    _log(
        events.FINANCE_ACCOUNT_CHANGED,
        actor,
        object_type="finance.Category",
        object_id=category.pk,
        action="category_created",
    )
    return category


# --- Recording money --------------------------------------------------------------------------


def _live_account(pk, field):
    account = Account.objects.filter(pk=pk, is_active=True).first()
    if account is None:
        _invalid(field, "Choose an open account from the list.")
    return account


def _live_category(pk, kind):
    category = Category.objects.filter(pk=pk, kind=kind, is_active=True).first()
    if category is None:
        _invalid("category", "Choose a category from the list.")
    return category


def _dates(entry_date, account):
    if entry_date > date.today():
        _invalid("entry_date", "The date cannot be in the future.")
    if entry_date < account.opening_date:
        _invalid("entry_date", "The date is before this account was opened.")


@transaction.atomic
def request_income(actor, data) -> ApprovalRequest:
    """Money received is not an official record until someone other than the recorder has
    verified it against evidence (D-143). This raises the verification request; the recorder
    then attaches the receipt or bank statement to it."""
    _need(actor, "CREATE")
    account = _live_account(data["account"], "account")
    category = _live_category(data["category"], "INCOME")
    amount = _amount(data["amount_tzs"])
    _dates(data["entry_date"], account)
    description = _clean(data["description"], "description")
    payload = {
        "what": "Income",
        "entry_kind": "INCOME",
        "account_id": str(account.pk),
        "account_name": account.name,
        "category_id": str(category.pk),
        "category_name": category.name,
        "entry_date": data["entry_date"].isoformat(),
        "payee": _clean(data.get("payee"), "payee", maximum=160, required=False),
        "reference": _clean(data.get("reference"), "reference", maximum=80, required=False),
        "needs_evidence": True,
    }
    request = approvals.request_finance_payment(
        actor,
        title=f"Verify income TZS {amount:,}: {description[:80]}",
        description=description,
        amount_tzs=amount,
        kind="",
        payload=payload,
    )
    _log(
        events.FINANCE_PAYMENT_REQUESTED,
        actor,
        object_type="approvals.ApprovalRequest",
        object_id=request.pk,
        request_number=request.request_number,
        kind="INCOME",
        amount_tzs=amount,
    )
    return request


def _has_evidence(request) -> bool:
    return Document.objects.filter(
        parent_type="approvals.ApprovalRequest", parent_id=request.pk, is_archived=False
    ).exists()


def _open_request_exists(**payload):
    qs = ApprovalRequest.objects.filter(request_type=FINANCE_PAYMENT, status__in=OPEN_STATUSES)
    for key, value in payload.items():
        qs = qs.filter(**{f"payload__{key}": value})
    return qs.exists()


@transaction.atomic
def request_payment(actor, data) -> ApprovalRequest:
    """Ask for an expense or a transfer. Nothing is posted until it is approved."""
    _need(actor, "CREATE")
    kind = data["kind"]
    account = _live_account(data["account"], "account")
    amount = _amount(data["amount_tzs"])
    _dates(data["entry_date"], account)
    to_account = category = None
    if kind == "TRANSFER":
        to_account = _live_account(data.get("to_account"), "to_account")
        if to_account.pk == account.pk:
            _invalid("to_account", "Choose a different account to move the money to.")
    else:
        category = _live_category(data.get("category"), "EXPENSE")
    description = _clean(data["description"], "description")
    _check_funds(_deltas(kind, False, account, to_account, amount))
    payload = {
        "what": "Transfer" if kind == "TRANSFER" else "Expense",
        "entry_kind": kind,
        "account_id": str(account.pk),
        "account_name": account.name,
        "to_account_id": str(to_account.pk) if to_account else None,
        "to_account_name": to_account.name if to_account else None,
        "category_id": str(category.pk) if category else None,
        "category_name": category.name if category else None,
        "entry_date": data["entry_date"].isoformat(),
        "payee": _clean(data.get("payee"), "payee", maximum=160, required=False),
        "reference": _clean(data.get("reference"), "reference", maximum=80, required=False),
    }
    if data.get("out_of_budget"):
        # The system has no budgets yet, so the requester declares it; the server escalates
        # the approval one level and the approvers see the reason (D-148).
        payload["out_of_budget"] = True
        payload["budget_note"] = _clean(data.get("budget_note"), "budget_note", maximum=300)
    title = (
        f"Transfer TZS {amount:,} from {account.name} to {to_account.name}"
        if kind == "TRANSFER"
        else f"Pay TZS {amount:,}: {description[:80]}"
    )
    request = approvals.request_finance_payment(
        actor,
        title=title,
        description=description,
        amount_tzs=amount,
        kind=category.risk_kind if category else "",
        payload=payload,
    )
    _log(
        events.FINANCE_PAYMENT_REQUESTED,
        actor,
        object_type="approvals.ApprovalRequest",
        object_id=request.pk,
        request_number=request.request_number,
        kind=kind,
        amount_tzs=amount,
    )
    return request


@transaction.atomic
def request_reversal(actor, entry_id, reason) -> ApprovalRequest:
    _need(actor, "CREATE")
    try:
        entry = LedgerEntry.objects.get(pk=entry_id)
    except LedgerEntry.DoesNotExist:
        raise NotFound() from None
    if entry.reverses_id:
        _invalid("entry", "A reversal cannot itself be reversed. Record a new entry instead.")
    if LedgerEntry.objects.filter(reverses=entry).exists():
        _invalid("entry", "This entry has already been reversed.")
    if _open_request_exists(reverses_id=str(entry.pk)):
        _invalid("entry", "There is already an open request to reverse this entry.")
    reason = _clean(reason, "reason")
    deltas = _deltas(entry.kind, True, entry.account, entry.to_account, entry.amount_tzs)
    _check_funds(deltas)
    payload = {
        "what": "Reversal",
        "entry_kind": entry.kind,
        "reverses_id": str(entry.pk),
        "reverses_number": entry.number,
        "account_name": entry.account.name,
        "to_account_name": entry.to_account.name if entry.to_account else None,
        "category_name": entry.category.name if entry.category else None,
        "entry_date": timezone.localdate().isoformat(),
    }
    request = approvals.request_finance_payment(
        actor,
        title=f"Reverse {entry.number} (TZS {entry.amount_tzs:,})",
        description=reason,
        amount_tzs=entry.amount_tzs,
        kind=entry.category.risk_kind if entry.category else "",
        payload=payload,
    )
    _log(
        events.FINANCE_PAYMENT_REQUESTED,
        actor,
        object_type="approvals.ApprovalRequest",
        object_id=request.pk,
        request_number=request.request_number,
        kind="REVERSAL",
        amount_tzs=entry.amount_tzs,
        reverses=entry.number,
    )
    return request


def post_approved(request, approver) -> LedgerEntry:
    """Called by the Approval Centre inside the approving transaction. Everything is checked
    again with the accounts locked, because things may have changed since the request."""
    p = request.payload
    if p.get("reverses_id"):
        original = LedgerEntry.objects.select_for_update().get(pk=p["reverses_id"])
        if LedgerEntry.objects.filter(reverses=original).exists():
            _invalid("entry", "This entry has already been reversed.")
        _check_funds(
            _deltas(original.kind, True, original.account, original.to_account, original.amount_tzs)
        )
        entry = LedgerEntry.objects.create(
            number=_next_number(),
            entry_date=timezone.localdate(),
            kind=original.kind,
            amount_tzs=original.amount_tzs,
            account=original.account,
            to_account=original.to_account,
            category=original.category,
            description=f"Reversal of {original.number}: {request.description}"[:300],
            payee=original.payee,
            reference=original.reference,
            reverses=original,
            request=request,
            recorded_by=request.requester,
            approved_by=approver,
        )
    elif p.get("entry_kind") == "INCOME":
        if not _has_evidence(request):
            _invalid(
                "evidence",
                "Attach the receipt or bank statement to this request before it can be verified.",
            )
        account = Account.objects.get(pk=p["account_id"])
        if not account.is_active:
            _invalid("account", f"{account.name} has been closed.")
        category = Category.objects.get(pk=p["category_id"])
        entry = LedgerEntry.objects.create(
            number=_next_number(),
            entry_date=date.fromisoformat(p["entry_date"]),
            kind="INCOME",
            amount_tzs=request.amount_tzs,
            account=account,
            category=category,
            description=request.description[:300],
            payee=p.get("payee", ""),
            reference=p.get("reference", ""),
            request=request,
            recorded_by=request.requester,
            approved_by=approver,
        )
    else:
        account = Account.objects.get(pk=p["account_id"])
        to_account = Account.objects.get(pk=p["to_account_id"]) if p.get("to_account_id") else None
        category = Category.objects.get(pk=p["category_id"]) if p.get("category_id") else None
        for acc in (account, to_account):
            if acc is not None and not acc.is_active:
                _invalid("account", f"{acc.name} has been closed.")
        _check_funds(_deltas(p["entry_kind"], False, account, to_account, request.amount_tzs))
        entry = LedgerEntry.objects.create(
            number=_next_number(),
            entry_date=date.fromisoformat(p["entry_date"]),
            kind=p["entry_kind"],
            amount_tzs=request.amount_tzs,
            account=account,
            to_account=to_account,
            category=category,
            description=request.description[:300],
            payee=p.get("payee", ""),
            reference=p.get("reference", ""),
            request=request,
            recorded_by=request.requester,
            approved_by=approver,
        )
    _log(
        events.FINANCE_ENTRY_POSTED,
        approver,
        entry,
        number=entry.number,
        kind=entry.kind,
        amount_tzs=entry.amount_tzs,
        request_number=request.request_number,
        reversal=bool(entry.reverses_id),
        requested_by=request.requester.username,
    )
    return entry


# --- Reading and reporting --------------------------------------------------------------------


def entries_queryset(params):
    qs = LedgerEntry.objects.select_related("account", "to_account", "category", "reverses")
    text = (params.get("q") or "").strip()
    if text:
        qs = qs.filter(
            Q(description__icontains=text)
            | Q(payee__icontains=text)
            | Q(reference__icontains=text)
            | Q(number__icontains=text)
        )
    for field, column in (("kind", "kind"), ("account", "account_id"), ("category", "category_id")):
        if params.get(field):
            qs = qs.filter(**{column: params[field]})
    try:
        if params.get("from"):
            qs = qs.filter(entry_date__gte=date.fromisoformat(params["from"]))
        if params.get("to"):
            qs = qs.filter(entry_date__lte=date.fromisoformat(params["to"]))
    except ValueError:
        _invalid("from", "Use dates like 2026-12-31.")
    return qs


def summary(start, end):
    """Totals for a period. Reversals net out; transfers are not income or expense."""
    qs = LedgerEntry.objects.filter(entry_date__gte=start, entry_date__lte=end)

    def total(kind):
        return _effect(qs.filter(kind=kind))

    def by_category(kind):
        rows = {}
        for e in qs.filter(kind=kind).select_related("category"):
            rows[e.category.name] = rows.get(e.category.name, 0) + (
                -e.amount_tzs if e.reverses_id else e.amount_tzs
            )
        return [{"category": k, "total_tzs": v} for k, v in sorted(rows.items())]

    income, expense = total("INCOME"), total("EXPENSE")
    return {
        "from": start.isoformat(),
        "to": end.isoformat(),
        "income_tzs": income,
        "expense_tzs": expense,
        "net_tzs": income - expense,
        "income_by_category": by_category("INCOME"),
        "expense_by_category": by_category("EXPENSE"),
    }


def _safe(cell):
    """Stop spreadsheet programs running a cell as a formula."""
    text = "" if cell is None else str(cell)
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv(actor, params) -> str:
    _need(actor, "EXPORT")
    rows = list(entries_queryset(params).order_by("entry_date", "created_at"))
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "Number",
            "Date",
            "Kind",
            "Amount (TZS)",
            "Account",
            "To account",
            "Category",
            "Description",
            "Payee",
            "Reference",
            "Reverses",
        ]
    )
    for e in rows:
        writer.writerow(
            [
                _safe(x)
                for x in (
                    e.number,
                    e.entry_date.isoformat(),
                    e.kind,
                    e.amount_tzs,
                    e.account.name,
                    e.to_account.name if e.to_account else "",
                    e.category.name if e.category else "",
                    e.description,
                    e.payee,
                    e.reference,
                    e.reverses.number if e.reverses_id else "",
                )
            ]
        )
    _log(
        events.FINANCE_EXPORTED,
        actor,
        object_type="finance.LedgerEntry",
        object_id="",
        rows=len(rows),
        filters={
            k: v
            for k, v in params.items()
            if k in ("kind", "account", "category", "from", "to", "q")
        },
    )
    return out.getvalue()


def pending_requests():
    return ApprovalRequest.objects.filter(
        request_type=FINANCE_PAYMENT, status__in=OPEN_STATUSES
    ).select_related("requester")
