"""Pull: the device asks what it should now hold (HYBRID_ARCHITECTURE 6.2).

The answer is worked out from three things: the change log (what changed after the device's
cursor), the permissions of the person *now* (what they may see), and a ledger of what this
device has already been sent. So a record that comes into scope sends itself, a record that
leaves scope is sent as a purge instruction, an archived or removed record as a tombstone, and
a response that never arrived is simply sent again: the ledger only counts a record as held
after the device's next request proves it got the earlier answer.

The cursor is ``<last change number>.<pull number>``. A first request, or a cursor this
server cannot read, gets a full snapshot.
"""

from __future__ import annotations

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.devices import services as devices

from . import changelog, history, registry
from .models import Change, Delivered, DeviceCursor

MAX_PAGE = 500


def parse_cursor(value) -> tuple[int, int] | None:
    if not isinstance(value, str) or value.count(".") != 1:
        return None
    left, right = value.split(".")
    if not (left.isdigit() and right.isdigit()) or len(left) > 18 or len(right) > 9:
        return None
    return int(left), int(right)


def _allowed(policy, device) -> bool:
    if policy.classification != "CHILD_SENSITIVE":
        return policy.offline_read
    # D-H1: only a trusted device, and only if the owner has turned this on.
    return bool(
        policy.offline_read
        and settings.TCOS_SYNC_CHILD_SENSITIVE
        and getattr(device, "trust_level", "") == "TRUSTED"
    )


def _acknowledge(device, epoch_in: int) -> None:
    """The device has shown (by its cursor) which earlier answers it received."""
    rows = Delivered.objects.filter(device=device)
    rows.filter(purging=True, epoch__lte=epoch_in).delete()  # purge instruction received
    rows.filter(confirmed=False, epoch__lte=epoch_in).update(confirmed=True)
    rows.filter(confirmed=False, epoch__gt=epoch_in).delete()  # never arrived: send again
    rows.filter(purging=True, epoch__gt=epoch_in).update(purging=False)  # purge again


def pull(user, device, *, cursor=None, limit=None, protocol_version=None, app_version="") -> dict:
    from .push import check_protocol

    started = timezone.now()
    protocol = check_protocol(protocol_version)
    size = min(max(int(limit or settings.TCOS_SYNC_PAGE_SIZE), 1), MAX_PAGE)
    state = devices.check_in(device)
    if not state["can_sync"]:
        return {"blocked": True, "device": state, "protocol_version": protocol}
    device.refresh_from_db()

    with transaction.atomic():
        counter, _ = DeviceCursor.objects.select_for_update().get_or_create(device=device)
        parsed = parse_cursor(cursor)
        snapshot = parsed is None
        if snapshot:
            Delivered.objects.filter(device=device).delete()
            seq_in = 0
        else:
            seq_in, epoch_in = parsed
            if epoch_in > counter.epoch:  # a cursor from the future is not one we issued
                Delivered.objects.filter(device=device).delete()
                snapshot, seq_in = True, 0
            else:
                _acknowledge(device, epoch_in)
        counter.epoch += 1
        counter.save(update_fields=["epoch"])
        epoch = counter.epoch
        high = changelog.high_water()

        touched = set(
            Change.objects.filter(seq__gt=seq_in, seq__lte=high)
            .order_by("seq")
            .values_list("entity_type", "entity_id", "seq")
        )
        latest: dict = {}
        for entity_type, entity_id, seq in touched:
            latest[(entity_type, entity_id)] = max(seq, latest.get((entity_type, entity_id), 0))

        candidates = []  # (change number, type, id, policy, id)
        purges = []  # (policy, id, ledger row)
        for policy in registry.all_policies():
            if not _allowed(policy, device):
                continue
            queryset = policy.scope(user)
            if policy.archived_q is not None:
                queryset = queryset.exclude(policy.archived_q)
            visible = {pk: version for pk, version in queryset.values_list("pk", "version")}
            held = {
                row.entity_id: row
                for row in Delivered.objects.filter(device=device, entity_type=policy.entity_type)
            }
            for pk, version in visible.items():
                row = held.get(pk)
                if row is None or row.version != version:
                    order = latest.get((policy.entity_type, pk), 0)
                    candidates.append((order, policy.entity_type, str(pk), policy, pk))
            for pk, row in held.items():
                if pk not in visible:
                    purges.append((policy, pk, row))

        candidates.sort(key=lambda item: (item[0], item[1], item[2]))
        page = candidates[:size]
        more = len(candidates) > size

        by_policy: dict = {}
        for _, _, _, policy, pk in page:
            by_policy.setdefault(policy.entity_type, (policy, []))[1].append(pk)
        records = []
        for entity_type, (policy, ids) in by_policy.items():
            live = {obj.pk: obj for obj in policy.scope(user).filter(pk__in=ids)}
            for pk in ids:
                obj = live.get(pk)
                if obj is None:
                    continue
                records.append(
                    {
                        "entity_type": entity_type,
                        "entity_id": str(pk),
                        "version": obj.version,
                        "data": policy.serialize(obj),
                    }
                )
                Delivered.objects.update_or_create(
                    device=device,
                    entity_type=entity_type,
                    entity_id=pk,
                    defaults={
                        "version": obj.version,
                        "epoch": epoch,
                        "confirmed": False,
                        "purging": False,
                    },
                )

        purge_out, tomb_out = [], []
        for policy, pk, row in purges:
            live = policy.model.objects.filter(pk=pk)
            gone = not live.exists() or (
                policy.archived_q is not None and live.filter(policy.archived_q).exists()
            )
            (tomb_out if gone else purge_out).append(
                {"entity_type": policy.entity_type, "entity_id": str(pk)}
            )
            Delivered.objects.filter(pk=row.pk).update(purging=True, epoch=epoch)

    history.record(
        user=user,
        device=device,
        direction="PULL",
        started=started,
        protocol_version=protocol,
        app_version=str(app_version or ""),
        sent_count=len(records),
        purged_count=len(purge_out) + len(tomb_out),
    )
    type(device).objects.filter(pk=device.pk).update(last_sync_at=timezone.now())
    return {
        "protocol_version": settings.TCOS_SYNC_PROTOCOL_VERSION,
        "snapshot": snapshot,
        "cursor": f"{high}.{epoch}",
        "has_more": more,
        "records": records,
        "tombstones": tomb_out,
        "purge": purge_out,
        "device": state,
        "server_time": timezone.now(),
    }
