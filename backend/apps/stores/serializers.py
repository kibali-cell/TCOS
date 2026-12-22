from rest_framework import serializers


class ItemInput(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    unit = serializers.CharField(max_length=20)
    category = serializers.CharField(max_length=60, required=False, allow_blank=True)
    reorder_level = serializers.IntegerField(min_value=0, max_value=1_000_000, required=False)


class ItemChangeInput(ItemInput):
    is_archived = serializers.BooleanField(required=False)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        for f in self.fields.values():
            f.required = False


class IssueInput(serializers.Serializer):
    item = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    department = serializers.UUIDField()
    reason = serializers.CharField(max_length=300)


class ReturnInput(serializers.Serializer):
    item = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=1, max_value=1_000_000)
    department = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class AdjustmentInput(serializers.Serializer):
    item = serializers.UUIDField()
    quantity = serializers.IntegerField(min_value=-1_000_000, max_value=1_000_000)
    reason = serializers.CharField(max_length=300)


def item(i, stock=None) -> dict:
    stock = getattr(i, "stock", stock)
    return {
        "id": str(i.pk),
        "code": i.code,
        "name": i.name,
        "unit": i.unit,
        "category": i.category,
        "reorder_level": i.reorder_level,
        "is_archived": i.is_archived,
        "stock": stock,
        "low": stock is not None and i.reorder_level > 0 and stock <= i.reorder_level,
    }


def movement(m) -> dict:
    return {
        "id": str(m.pk),
        "number": m.number,
        "item": {
            "id": str(m.item_id),
            "code": m.item.code,
            "name": m.item.name,
            "unit": m.item.unit,
        },
        "kind": m.kind,
        "kind_label": m.get_kind_display(),
        "quantity": m.quantity,
        "department": m.department.name if m.department_id else None,
        "reference": m.reference,
        "reason": m.reason,
        "recorded_by": m.recorded_by.full_name,
        "approved_by": m.approved_by.full_name if m.approved_by_id else None,
        "created_at": m.created_at.isoformat(),
    }
