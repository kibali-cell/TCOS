from rest_framework import serializers


class SupplierInput(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    contact_person = serializers.CharField(max_length=120, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=40, required=False, allow_blank=True)
    email = serializers.CharField(max_length=160, required=False, allow_blank=True)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    tin = serializers.CharField(max_length=30, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class SupplierChangeInput(SupplierInput):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        for f in self.fields.values():
            f.required = False


class RequisitionLineInput(serializers.Serializer):
    item = serializers.UUIDField(required=False, allow_null=True)
    description = serializers.CharField(max_length=200, required=False, allow_blank=True)
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    unit = serializers.CharField(max_length=20, required=False, allow_blank=True)
    estimated_unit_cost_tzs = serializers.IntegerField(min_value=0, max_value=10_000_000_000)

    def validate(self, attrs):
        if not attrs.get("item") and not (attrs.get("description") and attrs.get("unit")):
            raise serializers.ValidationError(
                "Choose a stock item, or give a description and a unit."
            )
        return attrs


class RequisitionInput(serializers.Serializer):
    department = serializers.UUIDField()
    needed_by = serializers.DateField(required=False, allow_null=True)
    justification = serializers.CharField(max_length=500)
    lines = RequisitionLineInput(many=True)


class PriceInput(serializers.Serializer):
    line = serializers.UUIDField()
    unit_cost_tzs = serializers.IntegerField(min_value=0, max_value=10_000_000_000)


class QuotationInput(serializers.Serializer):
    requisition = serializers.UUIDField()
    supplier = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=["WRITTEN", "MARKET_CHECK"])
    amount_tzs = serializers.IntegerField(min_value=1, max_value=10_000_000_000)
    quoted_on = serializers.DateField()
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class VarianceInput(serializers.Serializer):
    requisition = serializers.UUIDField()
    requested_total_tzs = serializers.IntegerField(min_value=1, max_value=10_000_000_000)
    justification = serializers.CharField(max_length=500)


class ExceptionInput(serializers.Serializer):
    requisition = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=["EMERGENCY", "SOLE_SOURCE"])
    justification = serializers.CharField(max_length=500)


class OrderInput(serializers.Serializer):
    requisition = serializers.UUIDField()
    supplier = serializers.UUIDField()
    selection_note = serializers.CharField(max_length=300, required=False, allow_blank=True)
    expected_date = serializers.DateField(required=False, allow_null=True)
    prices = PriceInput(many=True)


class ReceiptLineInput(serializers.Serializer):
    order_line = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=0, max_value=1_000_000)


class ReceiptInput(serializers.Serializer):
    order = serializers.UUIDField()
    delivery_note = serializers.CharField(max_length=80, required=False, allow_blank=True)
    discrepancy_note = serializers.CharField(max_length=500, required=False, allow_blank=True)
    lines = ReceiptLineInput(many=True)


def supplier(x) -> dict:
    return {
        "id": str(x.pk),
        "name": x.name,
        "contact_person": x.contact_person,
        "phone": x.phone,
        "email": x.email,
        "address": x.address,
        "tin": x.tin,
        "notes": x.notes,
        "is_active": x.is_active,
    }


def requisition(r) -> dict:
    return {
        "id": str(r.pk),
        "number": r.number,
        "department": {"id": str(r.department_id), "name": r.department.name},
        "requested_by": r.requested_by.full_name,
        "needed_by": r.needed_by.isoformat() if r.needed_by else None,
        "justification": r.justification,
        "estimated_total_tzs": r.estimated_total_tzs,
        "status": r.status,
        "status_label": r.get_status_display(),
        "request_id": str(r.request_id) if r.request_id else None,
        "approved_ceiling_tzs": r.approved_ceiling_tzs,
        "quotation_exception": r.quotation_exception,
        "quotations": [quotation(q) for q in r.quotations.all()],
        "order_id": str(r.order.pk) if hasattr(r, "order") else None,
        "lines": [
            {
                "id": str(line.pk),
                "item_id": str(line.item_id) if line.item_id else None,
                "description": line.description,
                "quantity": line.quantity,
                "unit": line.unit,
                "estimated_unit_cost_tzs": line.estimated_unit_cost_tzs,
            }
            for line in r.lines.all()
        ],
    }


def quotation(q) -> dict:
    return {
        "id": str(q.pk),
        "supplier": {"id": str(q.supplier_id), "name": q.supplier.name},
        "kind": q.kind,
        "kind_label": q.get_kind_display(),
        "amount_tzs": q.amount_tzs,
        "quoted_on": q.quoted_on.isoformat(),
        "note": q.note,
    }


def order(o) -> dict:
    return {
        "id": str(o.pk),
        "number": o.number,
        "requisition": {"id": str(o.requisition_id), "number": o.requisition.number},
        "supplier": {"id": str(o.supplier_id), "name": o.supplier.name},
        "expected_date": o.expected_date.isoformat() if o.expected_date else None,
        "total_tzs": o.total_tzs,
        "status": o.status,
        "status_label": o.get_status_display(),
        "issued_by": o.issued_by.full_name,
        "selection_note": o.selection_note,
        "has_discrepancy": any(g.discrepancy_note for g in o.receipts.all()),
        "lines": [
            {
                "id": str(line.pk),
                "description": line.description,
                "quantity": line.quantity,
                "unit": line.unit,
                "unit_cost_tzs": line.unit_cost_tzs,
                "quantity_received": line.quantity_received,
                "stocked": bool(line.item_id),
            }
            for line in o.lines.all()
        ],
        "receipts": [
            {
                "id": str(g.pk),
                "number": g.number,
                "delivery_note": g.delivery_note,
                "discrepancy_note": g.discrepancy_note,
                "created_at": g.created_at.isoformat(),
            }
            for g in o.receipts.all()
        ],
    }
