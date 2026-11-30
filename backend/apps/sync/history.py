"""Synchronisation history (append-only) and the limits on how often a device may ask."""

from __future__ import annotations

from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from rest_framework.exceptions import Throttled

from .models import Event


def check_rate(device_id) -> None:
    since = timezone.now() - timedelta(seconds=60)
    recent = Event.objects.filter(device_id=device_id, occurred_at__gte=since).count()
    if recent >= settings.TCOS_SYNC_MAX_REQUESTS_PER_MINUTE:
        raise Throttled(wait=30, detail="This device is synchronising too often. Wait a moment.")


def record(*, user, device, direction, started, protocol_version=0, app_version="", **counts):
    elapsed = int((timezone.now() - started).total_seconds() * 1000)
    return Event.objects.create(
        user_id=getattr(user, "pk", None),
        device_id=getattr(device, "pk", None),
        direction=direction,
        duration_ms=max(elapsed, 0),
        client_app_version=(app_version or "")[:40],
        protocol_version=protocol_version or 0,
        **counts,
    )


def event_out(e: Event) -> dict:
    return {
        "id": e.pk,
        "occurred_at": e.occurred_at,
        "user_id": str(e.user_id) if e.user_id else None,
        "device_id": str(e.device_id) if e.device_id else None,
        "direction": e.direction,
        "sent": e.sent_count,
        "purged": e.purged_count,
        "applied": e.applied_count,
        "merged": e.merged_count,
        "conflicts": e.conflict_count,
        "rejected": e.rejected_count,
        "requires_online": e.requires_online_count,
        "quarantined": e.quarantined_count,
        "error_code": e.error_code,
        "error_message": e.error_message,
        "duration_ms": e.duration_ms,
        "client_app_version": e.client_app_version,
        "protocol_version": e.protocol_version,
    }
