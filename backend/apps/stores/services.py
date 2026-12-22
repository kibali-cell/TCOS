"""All stock changes go through `post_movement` under a row lock, so stock can never go
negative and every change is in the append-only ledger and the audit log (D-161)."""

from django.db import transaction
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.approvals import services as approvals
from apps.approvals.models import STOCK_ADJUSTMENT
from apps.audit import events
from apps.audit.service import record as audit
from apps.organisation.models import Department
from apps.rbac.permissions import can

from .models import Item, StockMovement, StoresSequence


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _need(user, action):
    if not can(user, "stores", action):
        raise PermissionDenied("You do not have permission to do this.")


def next_number(prefix, width, per_year=True):
    key = f"{prefix}-{timezone.now().year}" if per_year else prefix
    StoresSequence.objects.bulk_create([StoresSequence(key=key)], ignore_conflicts=True)
    row = StoresSequence.objects.select_for_update().get(key=key)
    row.last_value += 1
    row.save(update_fields=["last_value"])
    return f"{key}-{row.last_value:0{width}d}"


def on_hand(item) -> int:
    return item.movements.aggregate(total=Coalesce(Sum("quantity"), 0))["total"]


def items_queryset(params):
    qs = Item.objects.annotate(stock=Coalesce(Sum("movements__quantity"), 0)).order_by("name")
    if q := (params.get("q") or "").strip():
        qs = qs.filter(Q(name__icontains=q) | Q(code__icontains=q) | Q(category__icontains=q))
    if params.get("archived") != "1":
        qs = qs.filter(is_archived=False)
    return qs


@transaction.atomic
def add_item(actor, data) -> Item:
    _need(actor, "CREATE")
    name = data["name"].strip()
    if Item.objects.filter(name__iexact=name).exists():
        _invalid("name", "There is already an item with that name.")
    item = Item.objects.create(
        code=next_number("ITM", 4, per_year=False),
        name=name,
        unit=data["unit"].strip(),
        category=(data.get("category") or "").strip(),
        reorder_level=data.get("reorder_level") or 0,
        created_by=actor,
    )
    audit(
        events.STORES_ITEM_ADDED,
        actor=actor,
        object_type="stores.Item",
        object_id=item.pk,
        metadata={"code": item.code},
    )
    return item


@transaction.atomic
def change_item(actor, pk, data) -> Item:
    _need(actor, "EDIT")
    item = Item.objects.select_for_update().get(pk=pk)
    changed = []
    for field in ("name", "unit", "category", "reorder_level", "is_archived"):
        if field in data and data[field] != getattr(item, field):
            value = data[field].strip() if isinstance(data[field], str) else data[field]
            if field == "name" and Item.objects.filter(name__iexact=value).exclude(pk=pk).exists():
                _invalid("name", "There is already an item with that name.")
            setattr(item, field, value)
            changed.append(field)
    if changed:
        item.save()
        audit(
            events.STORES_ITEM_CHANGED,
            actor=actor,
            object_type="stores.Item",
            object_id=item.pk,
            metadata={"code": item.code, "fields": changed},
        )
    return item


def post_movement(
    actor, item_id, kind, quantity, *, department=None, reference="", reason="", approved_by=None
) -> StockMovement:
    """Record one stock movement. `quantity` is signed already. Callers check permissions."""
    with transaction.atomic():
        item = Item.objects.select_for_update().get(pk=item_id)
        if item.is_archived:
            _invalid("item", "That item is archived.")
        if on_hand(item) + quantity < 0:
            _invalid("quantity", f"Only {on_hand(item)} {item.unit} in stock.")
        movement = StockMovement.objects.create(
            number=next_number("MOV", 6),
            item=item,
            kind=kind,
            quantity=quantity,
            department=department,
            reference=reference,
            reason=reason,
            recorded_by=actor,
            approved_by=approved_by,
        )
        audit(
            events.STORES_STOCK_MOVED,
            actor=actor,
            object_type="stores.StockMovement",
            object_id=movement.pk,
            metadata={
                "number": movement.number,
                "item": item.code,
                "kind": kind,
                "quantity": quantity,
            },
        )
        return movement


def issue(actor, data) -> StockMovement:
    _need(actor, "CREATE")
    department = Department.objects.filter(pk=data["department"], is_archived=False).first()
    if department is None:
        _invalid("department", "Choose the department the stock goes to.")
    reason = (data.get("reason") or "").strip()
    if not reason:
        _invalid("reason", "Say what the stock is for.")
    return post_movement(
        actor, data["item"], "ISSUE", -data["quantity"], department=department, reason=reason
    )


def return_to_stores(actor, data) -> StockMovement:
    _need(actor, "CREATE")
    department = None
    if data.get("department"):
        department = Department.objects.filter(pk=data["department"], is_archived=False).first()
        if department is None:
            _invalid("department", "Choose a department.")
    return post_movement(
        actor,
        data["item"],
        "RETURN",
        data["quantity"],
        department=department,
        reason=(data.get("reason") or "").strip(),
    )


@transaction.atomic
def request_adjustment(actor, data):
    """A count correction or write-off. Not applied until the Executive Director approves."""
    _need(actor, "CREATE")
    if data["quantity"] == 0:
        _invalid("quantity", "Enter the change in stock (a minus sign removes stock).")
    reason = (data.get("reason") or "").strip()
    if len(reason) < 10:
        _invalid("reason", "Explain the difference (count, damage, expiry, loss).")
    item = Item.objects.get(pk=data["item"])
    if on_hand(item) + data["quantity"] < 0:
        _invalid("quantity", f"Only {on_hand(item)} {item.unit} in stock.")
    request = approvals.raise_request(
        actor,
        request_type=STOCK_ADJUSTMENT,
        title=f"Stock adjustment: {item.code}",
        description=reason,
        department_id=None,
        payload={
            "item_id": str(item.pk),
            "item_code": item.code,
            "quantity": data["quantity"],
            "reason": reason,
        },
    )
    audit(
        events.STORES_ADJUSTMENT_REQUESTED,
        actor=actor,
        object_type="stores.Item",
        object_id=item.pk,
        metadata={"code": item.code, "quantity": data["quantity"]},
    )
    return request


def adjustment_decided(request, actor, *, approved):
    p = request.payload
    if not approved:
        audit(
            events.STORES_ADJUSTMENT_NOT_APPROVED,
            actor=actor,
            object_type="stores.Item",
            object_id=p["item_id"],
            metadata={"code": p["item_code"], "outcome": request.status},
        )
        return
    post_movement(
        request.requester,
        p["item_id"],
        "ADJUSTMENT",
        p["quantity"],
        reason=p["reason"],
        reference=request.request_number,
        approved_by=actor,
    )
