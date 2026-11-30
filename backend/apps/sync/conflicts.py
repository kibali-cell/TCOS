"""Conflicts: a device's change met a newer server version, so nothing was applied.

The person decides: keep the server version, apply their change on top of the current
record, or edit it. Applying is a new mutation, judged like any other: permission re-checked
now, validated, audited. Open conflicts never expire.
"""

from __future__ import annotations

import uuid

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.audit import events as audit_events
from apps.audit.service import record as audit

from . import push, registry
from .models import Conflict
from .outcomes import APPLIED, MERGED

RESOLUTIONS = ("KEEP_SERVER", "APPLY_MINE", "EDIT")


class AlreadyResolved(APIException):
    status_code = 409
    default_code = "already_resolved"
    default_detail = "This conflict has already been resolved."


def conflict_out(c: Conflict) -> dict:
    return {
        "id": str(c.pk),
        "entity_type": c.entity_type,
        "entity_id": str(c.entity_id),
        "status": c.status,
        "reason": c.reason,
        "base_version": c.base_version,
        "server_version": c.server_version,
        "server_snapshot": c.server_snapshot,
        "proposed_changes": c.proposed_changes,
        "created_at": c.created_at,
        "resolved_at": c.resolved_at,
    }


def _finish(c: Conflict, user, status: str, resolution_mutation_id=None) -> None:
    c.status = status
    c.resolved_by = user
    c.resolved_at = timezone.now()
    c.resolution_mutation_id = resolution_mutation_id
    c.save(update_fields=["status", "resolved_by", "resolved_at", "resolution_mutation_id"])
    audit(
        audit_events.SYNC_CONFLICT_RESOLVED,
        actor=user,
        object_type=c.entity_type,
        object_id=c.entity_id,
        changes={"status": {"from": "OPEN", "to": status}},
        metadata={"conflict": str(c.pk)},
    )


def resolve(user, device, conflict_id, resolution, mutation_id=None, changes=None) -> dict:
    if resolution not in RESOLUTIONS:
        raise ValidationError({"resolution": ["Choose keep server, apply mine, or edit."]})
    with transaction.atomic():
        c = Conflict.objects.select_for_update().filter(pk=conflict_id, user=user).first()
        if c is None:
            raise Http404
        if c.status != Conflict.State.OPEN:
            raise AlreadyResolved()
        if resolution == "KEEP_SERVER":
            _finish(c, user, Conflict.State.RESOLVED_SERVER)
            return {"resolved": True, "conflict": conflict_out(c), "result": None}

        if resolution == "EDIT":
            if not isinstance(changes, dict) or not changes:
                raise ValidationError({"changes": ["Send the edited fields."]})
            fields = changes
        else:
            fields = c.proposed_changes
        try:
            new_id = uuid.UUID(str(mutation_id))
        except ValueError as exc:
            raise ValidationError(
                {"mutation_id": ["Send a mutation_id so a repeat is not applied twice."]}
            ) from exc
        policy = registry.get(c.entity_type)
        current = (
            policy.model.objects.filter(pk=c.entity_id).values_list("version", flat=True).first()
            if policy
            else None
        )
        if current is None:
            raise ValidationError({"detail": ["The record no longer exists."]})
        m = {
            "mutation_id": new_id,
            "entity_type": c.entity_type,
            "entity_id": c.entity_id,
            "operation": c.mutation.operation,
            "base_version": current,  # the person has now seen the server's version
            "changed_fields": fields,
            "client_created_at": None,
        }
        result = push.process_parsed(user, device, m)
        if result["status"] in (APPLIED, MERGED):
            _finish(
                c,
                user,
                Conflict.State.RESOLVED_MINE if resolution == "APPLY_MINE" else "RESOLVED_EDITED",
                new_id,
            )
            return {"resolved": True, "conflict": conflict_out(c), "result": result}
        return {"resolved": False, "conflict": conflict_out(c), "result": result}
