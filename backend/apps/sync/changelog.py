"""Appending to the change log, in the same transaction as the change.

The append takes a transaction-level advisory lock so that the order of sequence numbers is
the order of commits: a device that pulls up to a sequence number has seen every change
committed before it, never skipping one that was still in flight. The audit chain lock is
taken first, always, so two transactions that touch both never wait on each other in
opposite orders. (At TCOS scale the lost write concurrency is irrelevant; revisit if the
institution grows far beyond a few dozen users.)
"""

from __future__ import annotations

import contextvars

from django.db import connection, transaction
from django.db.models.signals import post_delete, post_save

from . import registry
from .models import Change

CHANGE_LOCK_KEY = 0x7C05_5E0C

# Set while a device's change is being applied, so the log records where it came from.
source_device: contextvars.ContextVar = contextvars.ContextVar("sync_source_device", default=None)
acting_user: contextvars.ContextVar = contextvars.ContextVar("sync_acting_user", default=None)


def _lock() -> None:
    from apps.audit.service import CHAIN_LOCK_KEY

    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [CHAIN_LOCK_KEY])
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [CHANGE_LOCK_KEY])


def append(policy, obj, *, operation: str, fields=None) -> Change:
    with transaction.atomic():
        _lock()
        return Change.objects.create(
            entity_type=policy.entity_type,
            entity_id=obj.pk,
            operation=operation,
            version=getattr(obj, "version", 1),
            department_id=policy.department_of(obj),
            classification=policy.classification,
            fields=sorted(fields) if fields is not None else None,
            changed_by=getattr(acting_user.get(), "pk", None),
            source_device_id=source_device.get(),
        )


def append_for(obj, *, created: bool = False, fields=None, deleted: bool = False):
    policy = registry.for_model(type(obj))
    if policy is None or not policy.loggable(obj):
        return None
    if created:
        fields = None
    return append(policy, obj, operation="TOMBSTONE" if deleted else "UPSERT", fields=fields)


def _saved(sender, instance, created, update_fields, **kwargs):
    if kwargs.get("raw"):
        return
    append_for(instance, created=created, fields=update_fields)


def _deleted(sender, instance, **kwargs):
    append_for(instance, deleted=True)


def connect_signals() -> None:
    for policy in registry.all_policies():
        post_save.connect(
            _saved, sender=policy.model, dispatch_uid=f"sync-save-{policy.entity_type}"
        )
        post_delete.connect(
            _deleted, sender=policy.model, dispatch_uid=f"sync-delete-{policy.entity_type}"
        )


def high_water() -> int:
    last = Change.objects.order_by("-seq").values_list("seq", flat=True).first()
    return last or 0


def fields_changed_since(entity_type: str, entity_id, version: int | None):
    """The set of field names changed after ``version``, or None when that is not known."""
    if version is None:
        return None
    rows = Change.objects.filter(
        entity_type=entity_type, entity_id=entity_id, version__gt=version
    ).values_list("fields", flat=True)
    names: set = set()
    for item in rows:
        if item is None:
            return None
        names.update(item)
    return names
