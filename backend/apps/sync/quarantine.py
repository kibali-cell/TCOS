"""Accepting a held change (Slice 11).

A change a blocked device sent is held (Slice 8, 9). When an independent reviewer accepts it,
it is **applied through exactly the same checks as any push**: the person's permissions as
they are now, the record's version, the policy for that type, decisions refused, approvers
chosen by the server. If the change cannot be applied (the record moved on, the person lost
the permission, it is a decision), it stays held and the reviewer is told why; they can then
discard it with a reason. Nothing is applied by merely being accepted.
"""

from __future__ import annotations

import uuid

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import events as audit_events
from apps.audit.service import record as audit
from apps.devices import services as devices
from apps.devices.models import QuarantinedChange

from . import push
from .models import Conflict, Mutation
from .outcomes import APPLIED, MERGED, Outcome, Reject


def _parsed(change: QuarantinedChange) -> dict:
    payload = change.payload or {}
    fields = payload.get("changed_fields")
    if not isinstance(fields, dict):
        fields = {k: v for k, v in payload.items() if k != "base_version"}
    try:
        mutation_id = change.mutation_id
        entity_id = uuid.UUID(str(change.entity_id))
    except ValueError as exc:
        raise ValidationError(
            {"detail": ["This held change has no valid record id, so it cannot be applied."]}
        ) from exc
    base = payload.get("base_version")
    return {
        "mutation_id": mutation_id,
        "entity_type": change.entity_type,
        "entity_id": entity_id,
        "operation": change.operation.upper(),
        "base_version": base if isinstance(base, int) and not isinstance(base, bool) else None,
        "changed_fields": fields,
        "client_created_at": change.client_created_at,
    }


APPLIER = "system: held-change apply"  # the process that executes an approved change (D-116)


def identities(actor, change: QuarantinedChange) -> dict:
    """The three separate parties to an accepted held change, for the audit trail (D-116).

    * ``original_author``: the person whose device made the change. The change is applied
      as theirs; the reviewer never appears as its author.
    * ``approved_by``: the independent reviewer who authorised applying it.
    * ``applied_by``: the system process that executed it.
    """
    device = change.device
    user = device.assigned_user
    return {
        "original_author": str(user.pk),
        "original_author_name": user.full_name,
        "approved_by": str(actor.pk),
        "approved_by_name": actor.full_name,
        "applied_by": APPLIER,
        "device": str(device.pk),
        "device_name": device.name,
        "change_id": str(change.pk),
        "entity_type": change.entity_type,
        "entity_id": change.entity_id,
        "operation": change.operation,
        "originally_sent_at": change.client_created_at.isoformat()
        if change.client_created_at
        else None,
    }


def _refuse(actor, change, outcome: Outcome):
    audit(
        audit_events.QUARANTINE_APPLY_REFUSED,
        actor=actor,
        success=False,
        object_type="devices.QuarantinedChange",
        object_id=change.pk,
        metadata={
            "status": outcome.status,
            "reason_code": outcome.reason_code,
            **identities(actor, change),
        },
    )
    raise ValidationError(
        {
            "detail": [
                "This change could not be applied, so it is still held. "
                + (outcome.reason or "It is no longer allowed.")
                + " You can discard it with a reason."
            ]
        }
    )


def accept(actor, change: QuarantinedChange, note: str) -> QuarantinedChange:
    """Independent review, then apply. Raises a plain ValidationError when it cannot apply."""
    note = (note or "").strip()
    if not note:
        raise ValidationError({"note": ["Give a reason for the decision."]})
    refusal = None
    with transaction.atomic():
        change = (
            QuarantinedChange.objects.select_for_update(of=("self",))
            .select_related("device", "device__assigned_user")
            .get(pk=change.pk)
        )
        devices.check_reviewer(actor, change)
        device = change.device
        user = device.assigned_user
        m = _parsed(change)
        try:
            with transaction.atomic():  # a refused apply is rolled back to here
                outcome, snapshot = push._decide(user, device, m, allow_blocked=True)
        except Reject as error:
            outcome, snapshot = Outcome(error.status, None, error.code, error.message), None
        if outcome.status not in (APPLIED, MERGED):
            refusal = outcome
        else:
            row = (
                Mutation.objects.select_for_update()
                .filter(device=device, mutation_id=change.mutation_id)
                .first()
            )
            now = timezone.now()
            if row is None:
                try:
                    with transaction.atomic():
                        push._store(user, device, m, outcome, snapshot=snapshot)
                except IntegrityError:
                    pass
            else:
                row.status = outcome.status
                row.result_version = outcome.version
                row.reason_code = ""
                row.reason_detail = "Accepted by a reviewer after being held."
                row.applied_at = now
                row.save(
                    update_fields=[
                        "status",
                        "result_version",
                        "reason_code",
                        "reason_detail",
                        "applied_at",
                    ]
                )
                Conflict.objects.filter(mutation=row).delete()
            change.review_status = QuarantinedChange.Review.ACCEPTED
            change.reviewed_by = actor
            change.reviewed_at = now
            change.review_note = note[:500]
            change.applied_at = now
            change.save(
                update_fields=[
                    "review_status",
                    "reviewed_by",
                    "reviewed_at",
                    "review_note",
                    "applied_at",
                ]
            )
            audit(
                audit_events.QUARANTINE_APPLIED,
                actor=actor,
                object_type="devices.QuarantinedChange",
                object_id=change.pk,
                changes={"review_status": {"from": "PENDING", "to": "ACCEPTED"}},
                metadata={
                    **identities(actor, change),
                    "applied": True,
                    "outcome": outcome.status,
                    "result_version": outcome.version,
                    "approved_at": now.isoformat(),
                    "on_behalf_of": str(user.pk),
                },
            )
    if refusal is not None:  # outside the transaction so the audit row is kept
        _refuse(actor, change, refusal)
    return change
