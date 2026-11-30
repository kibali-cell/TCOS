"""Push: a device sends its queued changes, in order. Each is judged on its own, in its own
transaction, against the permissions and records as they are *now* (HYBRID_ARCHITECTURE 6.3).

Nothing the device says about authority, ordering, approvers, numbers or time is trusted:
the server's clock decides, the device's ``client_created_at`` is stored for information only.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.utils import OperationalError
from django.http import Http404
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework.exceptions import APIException, ValidationError

from apps.audit import context as audit_context
from apps.audit import events as audit_events
from apps.audit.service import record as audit
from apps.devices import services as devices

from . import changelog, history, registry
from .models import Conflict, Mutation
from .outcomes import (
    APPLIED,
    CONFLICT,
    MERGED,
    QUARANTINED,
    REJECTED,
    REQUIRES_ONLINE,
    ApplyContext,
    Outcome,
    Reject,
    RequiresOnline,
)

OPERATIONS = ("CREATE", "UPDATE", "ARCHIVE")
# Record types that hold decisions or the machinery of a decision. Sent from a device, the
# answer is always REQUIRES_ONLINE, whatever the operation (Slice 11, HYBRID 9.1).
DECISION_ENTITY_TYPES = frozenset(
    {
        "approvals.ApprovalAction",
        "approvals.ApprovalAssignee",
        "approvals.Decision",
        "approvals.TzsLimitPolicy",
    }
)
MAX_FIELDS_BYTES = 32 * 1024
RETRIES = 3


class ProtocolUnsupported(APIException):
    status_code = 426
    default_code = "protocol_unsupported"
    default_detail = "This app is out of date. Update it before synchronising."


def check_protocol(version) -> int:
    try:
        value = int(version)
    except (TypeError, ValueError):
        value = 0
    if (
        value < settings.TCOS_SYNC_MIN_PROTOCOL_VERSION
        or value > settings.TCOS_SYNC_PROTOCOL_VERSION
    ):
        raise ProtocolUnsupported()
    return value


class _Invalid(Exception):  # noqa: N818
    pass


def _parse(raw) -> dict:
    if not isinstance(raw, dict):
        raise _Invalid("Each change must be an object.")
    try:
        mutation_id = uuid.UUID(str(raw.get("mutation_id")))
    except ValueError as exc:
        raise _Invalid("Each change needs a mutation_id.") from exc
    entity_type = str(raw.get("entity_type") or "")[:60]
    operation = str(raw.get("operation") or "").upper()
    if operation not in OPERATIONS:
        raise _Invalid("The operation must be create, update or archive.")
    try:
        entity_id = uuid.UUID(str(raw.get("entity_id")))
    except ValueError as exc:
        raise _Invalid("Each change needs the id of the record.") from exc
    fields = raw.get("changed_fields", {})
    if not isinstance(fields, dict) or len(json.dumps(fields)) > MAX_FIELDS_BYTES:
        raise _Invalid("The changed fields are missing or too large.")
    base = raw.get("base_version")
    if base is not None:
        if isinstance(base, bool) or not isinstance(base, int) or base < 0:
            raise _Invalid("base_version must be a whole number.")
    client_time = None
    if raw.get("client_created_at"):
        parsed = parse_datetime(str(raw["client_created_at"]))
        client_time = parsed if isinstance(parsed, datetime) else None
    return {
        "mutation_id": mutation_id,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "operation": operation,
        "base_version": base,
        "changed_fields": fields,
        "client_created_at": client_time,
    }


def _lookup(user, device, mutation_id):
    if device is not None:
        return Mutation.objects.filter(device=device, mutation_id=mutation_id).first()
    return Mutation.objects.filter(device__isnull=True, user=user, mutation_id=mutation_id).first()


def result_of(row: Mutation) -> dict:
    conflict = Conflict.objects.filter(mutation=row).first() if row.status == CONFLICT else None
    return {
        "mutation_id": str(row.mutation_id),
        "status": row.status,
        "entity_type": row.entity_type,
        "entity_id": str(row.entity_id) if row.entity_id else None,
        "version": row.result_version,
        "reason_code": row.reason_code,
        "reason": row.reason_detail,
        "conflict_id": str(conflict.pk) if conflict else None,
    }


def _store(user, device, m, outcome: Outcome, *, snapshot=None) -> Mutation:
    now = timezone.now()
    row = Mutation.objects.create(
        device=device,
        mutation_id=m["mutation_id"],
        user=user,
        entity_type=m["entity_type"],
        entity_id=m["entity_id"],
        operation=m["operation"],
        base_version=m["base_version"],
        changed_fields=m["changed_fields"],
        status=outcome.status,
        result_version=outcome.version,
        reason_code=outcome.reason_code,
        reason_detail=outcome.reason[:400],
        client_created_at=m["client_created_at"],
        received_at=now,
        applied_at=now if outcome.status in (APPLIED, MERGED) else None,
        request_id=str(audit_context.current().get("request_id", ""))[:64],
    )
    if outcome.status == CONFLICT:
        Conflict.objects.create(
            mutation=row,
            user=user,
            entity_type=m["entity_type"],
            entity_id=m["entity_id"],
            base_version=m["base_version"],
            server_version=outcome.version or 0,
            server_snapshot=snapshot or {},
            proposed_changes=m["changed_fields"],
            reason=outcome.reason[:400],
        )
    _audit_outcome(user, device, row, m)
    return row


def _audit_outcome(user, device, row, m):
    if row.status in (APPLIED, MERGED):
        event = audit_events.SYNC_MUTATION_APPLIED
    elif row.status == CONFLICT:
        event = audit_events.SYNC_CONFLICT_OPENED
    elif row.status == QUARANTINED:
        event = audit_events.SYNC_MUTATION_QUARANTINED
    else:
        event = audit_events.SYNC_MUTATION_REFUSED
    audit(
        event,
        actor=user,
        object_type=row.entity_type,
        object_id=row.entity_id or "",
        success=row.status in (APPLIED, MERGED),
        # Which fields, never their values: a change may carry personal or financial detail.
        metadata={
            "status": row.status,
            "operation": row.operation,
            "mutation_id": str(row.mutation_id),
            "device": str(device.pk) if device else None,
            "fields": sorted(m["changed_fields"]),
            "reason_code": row.reason_code,
            "version": row.result_version,
        },
    )


def _decide(user, device, m, *, allow_blocked=False) -> tuple[Outcome, dict | None]:
    """Judge one change and apply it if it may be. Runs inside the mutation's transaction."""
    if not user.is_active:
        raise Reject("user_inactive", "Your account is no longer active.")
    if device is not None and device.status != "ACTIVE" and not allow_blocked:
        raise Reject("device_blocked", "This device is not allowed to synchronise.")
    if m["entity_type"] in DECISION_ENTITY_TYPES:
        # Reviewing, approving, rejecting and the steps behind them are never done from a queue.
        raise RequiresOnline(
            "online_only",
            "Approving, rejecting and reviewing are done online only, never from a device.",
        )
    policy = registry.get(m["entity_type"])
    if policy is None or (not policy.offline_read and not policy.operations):
        raise Reject("not_synced", "This kind of record is not changed from a device.")
    operation = m["operation"]
    if operation not in policy.operations:
        if policy.apply is None:
            raise Reject("read_only", "This kind of record is read only on a device.")
        raise RequiresOnline("online_only", "This change has to be made online.")

    instance = None
    snapshot = None
    merged = False
    if operation != "CREATE":
        scope = policy.scope(user).filter(pk=m["entity_id"]).values("pk")
        instance = policy.model.objects.select_for_update().filter(pk__in=scope).first()
        if instance is None:
            raise Reject("not_found", "This record is no longer available to you.")
        if instance.version != m["base_version"]:
            if policy.satisfied(instance, m["changed_fields"]):
                return Outcome(MERGED, instance.version), None
            changed = changelog.fields_changed_since(
                m["entity_type"], m["entity_id"], m["base_version"]
            )
            mine = set(m["changed_fields"])
            can_merge = (
                policy.conflict == registry.FIELD_MERGE
                and changed is not None
                and not (changed & mine)
                and mine <= set(policy.mergeable_fields)
            )
            if not can_merge:
                snapshot = policy.serialize(instance)
                return (
                    Outcome(
                        CONFLICT,
                        instance.version,
                        "version_changed",
                        "This record was changed by someone else since you last synchronised.",
                    ),
                    snapshot,
                )
            merged = True

    ctx = ApplyContext(
        user=user,
        device=device,
        entity_id=m["entity_id"],
        operation=operation,
        base_version=m["base_version"],
        changed_fields=m["changed_fields"],
        client_created_at=m["client_created_at"],
        instance=instance,
    )
    token_device = changelog.source_device.set(getattr(device, "pk", None))
    token_user = changelog.acting_user.set(user)
    try:
        outcome = policy.apply(ctx)
    finally:
        changelog.source_device.reset(token_device)
        changelog.acting_user.reset(token_user)
    if merged and outcome.status == APPLIED:
        outcome.status = MERGED
    return outcome, None


def process(user, device, raw) -> dict:
    """Apply one change, or return what happened to it before. Never raises for a bad change."""
    try:
        m = _parse(raw)
    except _Invalid as error:
        return {
            "mutation_id": str(raw.get("mutation_id")) if isinstance(raw, dict) else None,
            "status": REJECTED,
            "entity_type": str(raw.get("entity_type", "")) if isinstance(raw, dict) else "",
            "entity_id": None,
            "version": None,
            "reason_code": "invalid",
            "reason": str(error),
            "conflict_id": None,
        }
    return process_parsed(user, device, m)


def process_parsed(user, device, m) -> dict:
    for attempt in range(RETRIES):
        stored = _lookup(user, device, m["mutation_id"])
        if stored is not None:
            return result_of(stored)
        try:
            try:
                with transaction.atomic():
                    outcome, snapshot = _decide(user, device, m)
                    row = _store(user, device, m, outcome, snapshot=snapshot)
                return result_of(row)
            except Http404 as error:
                raise Reject("not_found", "That record no longer exists.") from error
        except Reject as refusal:
            # The apply (if it began) was rolled back with its transaction; record the refusal.
            try:
                with transaction.atomic():
                    row = _store(
                        user,
                        device,
                        m,
                        Outcome(refusal.status, None, refusal.code, refusal.message),
                    )
                return result_of(row)
            except IntegrityError:
                continue
        except IntegrityError:
            continue  # the same mutation was stored by a parallel retry: return its answer
        except OperationalError:
            if attempt == RETRIES - 1:
                raise
    stored = _lookup(user, device, m["mutation_id"])
    if stored is None:
        raise APIException("The change could not be recorded. Try again.")
    return result_of(stored)


def _quarantine(user, device, parsed: list[dict]) -> list[dict]:
    """A blocked device's changes are held for an independent reviewer and never applied."""
    items = [
        {
            "mutation_id": str(m["mutation_id"]),
            "entity_type": m["entity_type"],
            "entity_id": str(m["entity_id"]),
            "operation": m["operation"],
            "payload": {"changed_fields": m["changed_fields"], "base_version": m["base_version"]},
        }
        for m in parsed
    ]
    if items:
        try:
            devices.quarantine_changes(device, items)
        except ValidationError:
            raise
    results = []
    for m in parsed:
        with transaction.atomic():
            row = _lookup(user, device, m["mutation_id"])
            if row is None:
                try:
                    row = _store(
                        user,
                        device,
                        m,
                        Outcome(
                            QUARANTINED,
                            None,
                            "device_blocked",
                            "This device is not allowed to synchronise. "
                            "Your change is held for review and has not been applied.",
                        ),
                    )
                except IntegrityError:
                    row = _lookup(user, device, m["mutation_id"])
        results.append(result_of(row))
    return results


def push(user, device, payload: dict, *, request_size: int | None = None) -> dict:
    started = timezone.now()
    protocol = check_protocol(payload.get("protocol_version"))
    mutations = payload.get("mutations")
    if (
        not isinstance(mutations, list)
        or not mutations
        or len(mutations) > settings.TCOS_SYNC_MAX_MUTATIONS
    ):
        raise ValidationError(
            {"mutations": [f"Send between 1 and {settings.TCOS_SYNC_MAX_MUTATIONS} changes."]}
        )
    state = devices.check_in(device)
    device.refresh_from_db()
    if state["can_sync"]:
        results = [process(user, device, raw) for raw in mutations]
    else:
        parsed, results = [], []
        for raw in mutations:
            try:
                parsed.append(_parse(raw))
            except _Invalid:
                results.append(process(user, device, raw))  # stays a plain rejection
        results = _quarantine(user, device, parsed) + results
    count = lambda status: sum(1 for r in results if r["status"] == status)  # noqa: E731
    history.record(
        user=user,
        device=device,
        direction="PUSH",
        started=started,
        protocol_version=protocol,
        app_version=str(payload.get("app_version") or ""),
        applied_count=count(APPLIED),
        merged_count=count(MERGED),
        conflict_count=count(CONFLICT),
        rejected_count=count(REJECTED),
        requires_online_count=count(REQUIRES_ONLINE),
        quarantined_count=count(QUARANTINED),
    )
    if state["can_sync"]:
        type(device).objects.filter(pk=device.pk).update(last_sync_at=timezone.now())
    return {
        "protocol_version": settings.TCOS_SYNC_PROTOCOL_VERSION,
        "results": results,
        "device": state,
    }
