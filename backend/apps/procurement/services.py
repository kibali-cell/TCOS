"""Procurement rules (D-162 to D-166). Separation of duties is enforced here, not in the UI:
whoever raises a requisition cannot issue its order; whoever issues the order cannot receive
the goods; nobody decides their own requisition (Approval Centre)."""

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.approvals import services as approvals
from apps.approvals.models import OPEN_STATUSES, PURCHASE_REQUISITION
from apps.audit import events
from apps.audit.service import record as audit
from apps.organisation.models import Department
from apps.rbac.permissions import can
from apps.stores import services as stores
from apps.stores.models import Item

from .models import (
    GoodsReceipt,
    OrderLine,
    ProcurementSequence,
    PurchaseOrder,
    ReceiptLine,
    Requisition,
    RequisitionLine,
    Supplier,
)

# An order may cost up to this much more than the approved estimate (prices move). More than
# that needs a new requisition. A provisional rule for the Board to confirm.
PRICE_TOLERANCE_PERCENT = 10


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _need(user, action):
    if not can(user, "procurement", action):
        raise PermissionDenied("You do not have permission to do this.")


def _number(prefix, width=4):
    key = f"{prefix}-{timezone.now().year}"
    ProcurementSequence.objects.bulk_create([ProcurementSequence(key=key)], ignore_conflicts=True)
    row = ProcurementSequence.objects.select_for_update().get(key=key)
    row.last_value += 1
    row.save(update_fields=["last_value"])
    return f"{key}-{row.last_value:0{width}d}"


def _log(event, actor, object_type, object_id, **meta):
    audit(event, actor=actor, object_type=object_type, object_id=object_id, metadata=meta)


# --- Suppliers ------------------------------------------------------------------------------

SUPPLIER_FIELDS = ("name", "contact_person", "phone", "email", "address", "tin", "notes")


@transaction.atomic
def add_supplier(actor, data) -> Supplier:
    _need(actor, "CREATE")
    name = data["name"].strip()
    if Supplier.objects.filter(name__iexact=name).exists():
        _invalid("name", "There is already a supplier with that name.")
    values = {f: (data.get(f) or "").strip() for f in SUPPLIER_FIELDS}
    values["name"] = name
    supplier = Supplier.objects.create(created_by=actor, **values)
    _log(events.PROCUREMENT_SUPPLIER_ADDED, actor, "procurement.Supplier", supplier.pk, name=name)
    return supplier


@transaction.atomic
def change_supplier(actor, pk, data) -> Supplier:
    _need(actor, "EDIT")
    supplier = Supplier.objects.select_for_update().get(pk=pk)
    changed = []
    for field in (*SUPPLIER_FIELDS, "is_active"):
        if field in data and data[field] != getattr(supplier, field):
            value = data[field].strip() if isinstance(data[field], str) else data[field]
            if (
                field == "name"
                and Supplier.objects.filter(name__iexact=value).exclude(pk=pk).exists()
            ):
                _invalid("name", "There is already a supplier with that name.")
            setattr(supplier, field, value)
            changed.append(field)
    if changed:
        supplier.save()
        _log(
            events.PROCUREMENT_SUPPLIER_CHANGED,
            actor,
            "procurement.Supplier",
            supplier.pk,
            fields=changed,
        )
    return supplier


# --- Requisitions ---------------------------------------------------------------------------


@transaction.atomic
def raise_requisition(actor, data) -> Requisition:
    """Procurement staff and storekeepers may raise one; the head of the department decides."""
    if not (can(actor, "procurement", "CREATE") or can(actor, "stores", "CREATE")):
        raise PermissionDenied("You do not have permission to do this.")
    department = Department.objects.filter(pk=data["department"], is_archived=False).first()
    if department is None:
        _invalid("department", "Choose the department that needs the goods.")
    lines = data.get("lines") or []
    if not lines:
        _invalid("lines", "Add at least one line.")
    total = 0
    clean = []
    for line in lines:
        item = None
        if line.get("item"):
            item = Item.objects.filter(pk=line["item"], is_archived=False).first()
            if item is None:
                _invalid("lines", "One of the stock items does not exist.")
        total += line["quantity"] * line["estimated_unit_cost_tzs"]
        clean.append((item, line))
    if total <= 0:
        _invalid("lines", "The estimated cost must be more than zero.")
    requisition = Requisition.objects.create(
        number=_number("REQ"),
        department=department,
        requested_by=actor,
        needed_by=data.get("needed_by"),
        justification=data["justification"].strip(),
        estimated_total_tzs=total,
    )
    for item, line in clean:
        RequisitionLine.objects.create(
            requisition=requisition,
            item=item,
            description=(line.get("description") or (item.name if item else "")).strip(),
            quantity=line["quantity"],
            unit=(line.get("unit") or (item.unit if item else "")).strip(),
            estimated_unit_cost_tzs=line["estimated_unit_cost_tzs"],
        )
    request = approvals.raise_request(
        actor,
        request_type=PURCHASE_REQUISITION,
        title=f"Purchase requisition {requisition.number}",
        description=requisition.justification,
        department_id=department.pk,
        amount=total,
        payload={
            "requisition_id": str(requisition.pk),
            "number": requisition.number,
            "department": department.name,
            "line_count": len(clean),
            "estimated_total_tzs": total,
            "needed_by": data["needed_by"].isoformat() if data.get("needed_by") else None,
        },
    )
    requisition.request = request
    requisition.save(update_fields=["request"])
    _log(
        events.PROCUREMENT_REQUISITION_RAISED,
        actor,
        "procurement.Requisition",
        requisition.pk,
        number=requisition.number,
        total_tzs=total,
    )
    return requisition


def requisition_decided(request, actor, *, approved):
    row = (
        Requisition.objects.select_for_update()
        .filter(pk=request.payload.get("requisition_id"))
        .first()
    )
    if row is None or row.status != "PENDING":
        return
    if approved:
        row.status = "APPROVED"
    else:
        row.status = "CANCELLED" if request.status == "CANCELLED" else "REJECTED"
    row.decided_at = timezone.now()
    row.save(update_fields=["status", "decided_at"])
    _log(
        events.PROCUREMENT_REQUISITION_DECIDED,
        actor,
        "procurement.Requisition",
        row.pk,
        number=row.number,
        outcome=row.status,
    )


# --- Orders ---------------------------------------------------------------------------------


@transaction.atomic
def issue_order(actor, data) -> PurchaseOrder:
    _need(actor, "CREATE")
    requisition = Requisition.objects.select_for_update().filter(pk=data["requisition"]).first()
    if requisition is None:
        _invalid("requisition", "Choose a requisition.")
    if requisition.status != "APPROVED":
        _invalid("requisition", "Only an approved requisition can be ordered.")
    if requisition.requested_by_id == actor.pk:
        _invalid(
            "requisition", "You raised this requisition, so someone else must place the order."
        )
    supplier = Supplier.objects.filter(pk=data["supplier"], is_active=True).first()
    if supplier is None:
        _invalid("supplier", "Choose an active supplier.")
    costs = {str(c["line"]): c["unit_cost_tzs"] for c in data.get("prices") or []}
    lines = list(requisition.lines.all())
    if {str(line.pk) for line in lines} != set(costs):
        _invalid("prices", "Give the agreed unit price for every line.")
    total = sum(line.quantity * costs[str(line.pk)] for line in lines)
    limit = requisition.estimated_total_tzs * (100 + PRICE_TOLERANCE_PERCENT) // 100
    if total > limit:
        _invalid(
            "prices",
            f"The order (TZS {total:,}) is more than {PRICE_TOLERANCE_PERCENT}% above the approved "
            f"estimate (TZS {requisition.estimated_total_tzs:,}). Raise a new requisition.",
        )
    order = PurchaseOrder.objects.create(
        number=_number("PO"),
        requisition=requisition,
        supplier=supplier,
        expected_date=data.get("expected_date"),
        total_tzs=total,
        issued_by=actor,
    )
    for line in lines:
        OrderLine.objects.create(
            order=order,
            requisition_line=line,
            item=line.item,
            description=line.description,
            quantity=line.quantity,
            unit=line.unit,
            unit_cost_tzs=costs[str(line.pk)],
        )
    requisition.status = "ORDERED"
    requisition.save(update_fields=["status"])
    _log(
        events.PROCUREMENT_ORDER_ISSUED,
        actor,
        "procurement.PurchaseOrder",
        order.pk,
        number=order.number,
        total_tzs=total,
    )
    return order


@transaction.atomic
def cancel_order(actor, pk) -> PurchaseOrder:
    _need(actor, "EDIT")
    order = PurchaseOrder.objects.select_for_update().get(pk=pk)
    if order.status != "ISSUED" or order.receipts.exists():
        _invalid("status", "Only an order with nothing received can be cancelled.")
    order.status = "CANCELLED"
    order.save(update_fields=["status"])
    _log(
        events.PROCUREMENT_ORDER_CANCELLED,
        actor,
        "procurement.PurchaseOrder",
        order.pk,
        number=order.number,
    )
    return order


@transaction.atomic
def receive_goods(actor, data) -> GoodsReceipt:
    """Goods received note. Needs the stores key, and a different person from the one who
    placed the order. Lines linked to a stock item add to stock."""
    if not can(actor, "stores", "CREATE"):
        raise PermissionDenied("You do not have permission to do this.")
    order = PurchaseOrder.objects.select_for_update().filter(pk=data["order"]).first()
    if order is None:
        _invalid("order", "Choose an order.")
    if order.status in ("CANCELLED", "RECEIVED"):
        _invalid("order", "This order is not open for receiving.")
    if order.issued_by_id == actor.pk:
        _invalid("order", "You placed this order, so someone else must receive the goods.")
    wanted = {}
    for line in data.get("lines") or []:
        if line["quantity"] > 0:
            wanted[str(line["order_line"])] = (
                wanted.get(str(line["order_line"]), 0) + line["quantity"]
            )
    if not wanted:
        _invalid("lines", "Enter a quantity for at least one line.")
    lines = {str(ol.pk): ol for ol in OrderLine.objects.select_for_update().filter(order=order)}
    for key, qty in wanted.items():
        ol = lines.get(key)
        if ol is None:
            _invalid("lines", "A line does not belong to this order.")
        if ol.quantity_received + qty > ol.quantity:
            _invalid(
                "lines",
                f"{ol.description}: only {ol.quantity - ol.quantity_received} still expected.",
            )
    receipt = GoodsReceipt.objects.create(
        number=_number("GRN"),
        order=order,
        delivery_note=(data.get("delivery_note") or "").strip(),
        received_by=actor,
    )
    for key, qty in wanted.items():
        ol = lines[key]
        ReceiptLine.objects.create(receipt=receipt, order_line=ol, quantity=qty)
        ol.quantity_received += qty
        ol.save(update_fields=["quantity_received"])
        if ol.item_id:
            stores.post_movement(actor, ol.item_id, "RECEIPT", qty, reference=receipt.number)
    done = all(ol.quantity_received >= ol.quantity for ol in lines.values())
    order.status = "RECEIVED" if done else "PARTLY_RECEIVED"
    order.save(update_fields=["status"])
    _log(
        events.PROCUREMENT_GOODS_RECEIVED,
        actor,
        "procurement.GoodsReceipt",
        receipt.pk,
        number=receipt.number,
        order=order.number,
    )
    return receipt


def requisitions_queryset(params):
    qs = Requisition.objects.select_related(
        "department", "requested_by", "request"
    ).prefetch_related("lines")
    if params.get("status"):
        qs = qs.filter(status=params["status"])
    if q := (params.get("q") or "").strip():
        qs = qs.filter(Q(number__icontains=q) | Q(justification__icontains=q))
    return qs


def orders_queryset(params):
    qs = PurchaseOrder.objects.select_related(
        "supplier", "requisition", "issued_by"
    ).prefetch_related("lines", "receipts")
    if params.get("status"):
        qs = qs.filter(status=params["status"])
    if q := (params.get("q") or "").strip():
        qs = qs.filter(Q(number__icontains=q) | Q(supplier__name__icontains=q))
    return qs


def open_requests_count():
    return Requisition.objects.filter(status="PENDING").count()


_ = OPEN_STATUSES
