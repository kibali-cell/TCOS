"""Services for the test-only LedgerEntry: what a Phase Two financial module would write."""

from rest_framework.exceptions import ValidationError

from .models import LedgerEntry


def scope(user):
    return LedgerEntry.objects.filter(created_by=user)


def serialize(entry):
    return {
        "id": str(entry.pk),
        "status": entry.status,
        "description": entry.description,
        "amount_tzs": entry.amount_tzs,
        "version": entry.version,
    }


def _content(data):
    amount = data.get("amount_tzs", 0)
    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        raise ValidationError({"amount_tzs": ["Enter a whole number of shillings."]})
    return {"description": str(data.get("description", ""))[:200], "amount_tzs": amount}


def create(user, data, *, entity_id, origin_device_id):
    existing = LedgerEntry.objects.filter(pk=entity_id).first()
    if existing is not None:
        return existing
    return LedgerEntry.objects.create(
        pk=entity_id,
        created_by=user,
        created_offline=True,
        origin_device_id=origin_device_id,
        **_content(data),
    )


def update(user, entry, data):
    for key, value in _content({**serialize(entry), **data}).items():
        setattr(entry, key, value)
    entry.version += 1
    entry.save()
    return entry
