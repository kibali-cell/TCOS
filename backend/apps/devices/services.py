"""Device registry rules (D-085 #1 to #4, HYBRID_ARCHITECTURE section 10).

* An Administrator registers a device and receives a one-time enrolment code.
* The user enters the code on the device; the device proves it holds the key it registers.
* An Administrator or Executive Director revokes; a user may suspend their own device.
* A revoked device is final: it is wiped and must be registered again. A suspended or
  expired device returns only when an Administrator reactivates it after a recorded
  identity check.
* Changes a blocked device sends are quarantined; someone independent decides.
"""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.accounts.models import User, UserSession
from apps.audit import events as audit_events
from apps.audit.service import record as audit

from . import proof
from .models import Device, DeviceChallenge, DeviceEnrolmentCode, QuarantinedChange

# No 0/O/1/I/L so a code read out over the phone is not misheard.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
MAX_QUARANTINE_BATCH = 100
MAX_PAYLOAD_BYTES = 64 * 1024


class Conflict(APIException):
    status_code = 409
    default_code = "conflict"
    default_detail = "This is not possible in the device's current state."


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def normalise_code(code: str) -> str:
    return "".join(ch for ch in (code or "").upper() if ch.isalnum())


def _new_code() -> str:
    raw = "".join(secrets.choice(CODE_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def _audit(event, actor, device, **extra):
    audit(
        event,
        actor=actor,
        object_type="devices.Device",
        object_id=device.pk,
        department_id=getattr(device.assigned_user, "department_id", None),
        **extra,
    )


def _bump(device: Device, *fields: str) -> None:
    device.version += 1
    device.save(update_fields=[*fields, "version", "updated_at"])


# --- Registration and enrolment ------------------------------------------------------------


def _issue_code(actor: User, device: Device) -> str:
    # A new code retires older unused ones, so only the latest works.
    now = timezone.now()
    device.codes.filter(used_at__isnull=True).update(used_at=now)
    code = _new_code()
    DeviceEnrolmentCode.objects.create(
        device=device,
        code_hash=_hash(normalise_code(code)),
        expires_at=now + timedelta(hours=settings.TCOS_DEVICE_ENROLMENT_HOURS),
        created_by=actor,
    )
    return code


@transaction.atomic
def register_device(
    actor: User, *, name: str, device_type: str, assigned_user: User | None = None
) -> tuple[Device, str]:
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": ["Give the device a name."]})
    if device_type not in Device.Type.values:
        raise ValidationError({"device_type": ["Choose computer, tablet or smartphone."]})
    if assigned_user is not None and not assigned_user.is_active:
        raise ValidationError({"assigned_user": ["That account is not active."]})
    device = Device.objects.create(
        name=name[:120], device_type=device_type, assigned_user=assigned_user, registered_by=actor
    )
    code = _issue_code(actor, device)
    _audit(
        audit_events.DEVICE_REGISTERED,
        actor,
        device,
        changes={"name": name, "device_type": device_type},
        metadata={"assigned_user": str(assigned_user.pk) if assigned_user else None},
    )
    return device, code


@transaction.atomic
def new_enrolment_code(actor: User, device: Device) -> str:
    device = Device.objects.select_for_update().get(pk=device.pk)
    if device.status != Device.Status.PENDING_ENROLMENT:
        raise Conflict("Only a device that is waiting to be enrolled can have a new code.")
    code = _issue_code(actor, device)
    _audit(audit_events.DEVICE_ENROLMENT_CODE_ISSUED, actor, device)
    return code


class _Refused(Exception):
    def __init__(self, why: str):
        self.why = why


def _enrol_refused(user: User, why: str) -> None:
    audit(
        audit_events.DEVICE_ENROLMENT_FAILED,
        actor=user,
        object_type="devices.Device",
        success=False,
        metadata={"why": why},
    )


def enrol_device(user: User, *, code: str, public_key: str, signature: str, session_key=None):
    """The signed-in user enrols the device the code belongs to.

    Every refusal gives the same message, so codes cannot be probed. Refusals are audited
    after the transaction ends, so the audit row is not rolled back with it.
    """
    normal = normalise_code(code)
    try:
        proof.load_public_key(public_key)
    except proof.BadKey as exc:
        raise ValidationError({"public_key": [str(exc)]}) from exc
    try:
        with transaction.atomic():
            row = (
                DeviceEnrolmentCode.objects.select_for_update()
                .select_related("device")
                .filter(code_hash=_hash(normal))
                .first()
            )
            now = timezone.now()
            if row is None or row.used_at is not None or row.expires_at <= now:
                raise _Refused("bad_or_expired_code")
            device = Device.objects.select_for_update().get(pk=row.device_id)
            if device.status != Device.Status.PENDING_ENROLMENT:
                raise _Refused("device_not_pending")
            if device.assigned_user_id and device.assigned_user_id != user.pk:
                raise _Refused("other_user")
            if not proof.verify(public_key, proof.enrol_message(normal), signature):
                raise _Refused("bad_signature")
            row.used_at = now
            row.save(update_fields=["used_at"])
            device.public_key = public_key.strip()
            device.assigned_user = user
            device.status = Device.Status.ACTIVE
            device.enrolled_at = now
            device.last_seen_at = now
            device.lease_expires_at = now + timedelta(days=settings.TCOS_DEVICE_LEASE_DAYS)
            device.version += 1
            device.save()
            if session_key:
                UserSession.objects.filter(session_key=session_key, ended_at__isnull=True).update(
                    device=device
                )
            _audit(audit_events.DEVICE_ENROLLED, user, device)
    except _Refused as refused:
        _enrol_refused(user, refused.why)
        raise ValidationError({"code": ["This code is not valid or has expired."]}) from None
    return device


# --- Proof of possession (challenge, check-in, session link) --------------------------------


def issue_challenge(device_id) -> DeviceChallenge:
    """Hand out a nonce. Unknown ids get one too, so the answer does not reveal which exist."""
    now = timezone.now()
    DeviceChallenge.objects.filter(expires_at__lt=now - timedelta(hours=1)).delete()
    recent = DeviceChallenge.objects.filter(
        device_id=device_id, created_at__gt=now - timedelta(minutes=1)
    ).count()
    if recent >= 10:
        from rest_framework.exceptions import Throttled

        raise Throttled(wait=60)
    return DeviceChallenge.objects.create(
        device_id=device_id,
        nonce=secrets.token_hex(24),
        expires_at=now + timedelta(seconds=settings.TCOS_DEVICE_CHALLENGE_SECONDS),
    )


def authenticate_device(device_id, challenge_id, signature: str) -> Device:
    """Return the device if the signature over its challenge is valid; otherwise refuse.

    The challenge is consumed whether or not the signature is good.
    """
    why = None
    device = None
    with transaction.atomic():
        challenge = (
            DeviceChallenge.objects.select_for_update()
            .filter(pk=challenge_id, device_id=device_id)
            .first()
        )
        now = timezone.now()
        if challenge is None or challenge.used_at is not None or challenge.expires_at <= now:
            why = "bad_challenge"
        else:
            challenge.used_at = now
            challenge.save(update_fields=["used_at"])
            device = Device.objects.filter(pk=device_id).first()
            if (
                device is None
                or not device.public_key
                or not proof.verify(
                    device.public_key,
                    proof.checkin_message(device.pk, challenge.nonce),
                    signature,
                )
            ):
                why = "bad_signature"
    if why:
        audit(
            audit_events.DEVICE_PROOF_REFUSED,
            object_type="devices.Device",
            object_id=device_id,
            success=False,
            metadata={"why": why},
        )
        raise PermissionDenied("The device could not be verified.", "device_proof_failed")
    return device


def check_in(device: Device, *, wiped: bool = False) -> dict:
    """What the device must do now. Renews the lease only for an active device."""
    now = timezone.now()
    with transaction.atomic():
        device = Device.objects.select_for_update().get(pk=device.pk)
        if device.status == Device.Status.ACTIVE and (
            device.lease_expires_at is None or device.lease_expires_at <= now
        ):
            device.status = Device.Status.EXPIRED
            _bump(device, "status")
            _audit(audit_events.DEVICE_EXPIRED, None, device)
        device.last_seen_at = now
        wipe = device.status in (Device.Status.REVOKED, Device.Status.EXPIRED)
        update = ["last_seen_at"]
        if device.status == Device.Status.ACTIVE:
            device.lease_expires_at = now + timedelta(days=settings.TCOS_DEVICE_LEASE_DAYS)
            update.append("lease_expires_at")
        if wiped and wipe and device.wipe_acknowledged_at is None:
            device.wipe_acknowledged_at = now
            update.append("wipe_acknowledged_at")
            _audit(audit_events.DEVICE_WIPE_ACKNOWLEDGED, None, device)
        device.save(update_fields=update)
    return device_state(device)


def device_state(device: Device) -> dict:
    return {
        "device_id": str(device.pk),
        "status": device.status,
        "wipe": device.status in (Device.Status.REVOKED, Device.Status.EXPIRED),
        "locked": device.status == Device.Status.SUSPENDED,
        "can_sync": device.status == Device.Status.ACTIVE,
        "lease_expires_at": device.lease_expires_at,
        "lock_after_seconds": settings.TCOS_INACTIVITY_LOCK_SECONDS,
    }


def link_session(user: User, device: Device, session_key: str) -> None:
    """Tie the signed-in session to a proven device, so blocking the device ends it."""
    if device.status != Device.Status.ACTIVE or device.assigned_user_id != user.pk:
        raise PermissionDenied("This device cannot be used by this account.", "device_not_usable")
    UserSession.objects.filter(session_key=session_key, ended_at__isnull=True).update(device=device)
    audit(
        audit_events.DEVICE_SESSION_LINKED,
        actor=user,
        object_type="devices.Device",
        object_id=device.pk,
    )


# --- Administration ------------------------------------------------------------------------


def _end_device_sessions(device: Device, actor: User | None) -> int:
    from apps.accounts import services as account_services

    count = 0
    for row in UserSession.objects.filter(device=device, ended_at__isnull=True):
        account_services.end_session(row, UserSession.EndReason.DEVICE_BLOCKED)
        count += 1
    return count


@transaction.atomic
def update_device(actor: User, device: Device, *, name: str) -> Device:
    name = (name or "").strip()
    if not name:
        raise ValidationError({"name": ["Give the device a name."]})
    old = device.name
    device.name = name[:120]
    _bump(device, "name")
    _audit(audit_events.DEVICE_UPDATED, actor, device, changes={"name": {"from": old, "to": name}})
    return device


@transaction.atomic
def revoke_device(actor: User, device: Device, reason: str) -> Device:
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError({"reason": ["Say why the device is being revoked."]})
    device = Device.objects.select_for_update().get(pk=device.pk)
    if device.status == Device.Status.REVOKED:
        raise Conflict("This device is already revoked.")
    old = device.status
    device.status = Device.Status.REVOKED
    device.revoked_at = timezone.now()
    device.revoked_by = actor
    device.revoke_reason = reason[:300]
    device.codes.filter(used_at__isnull=True).update(used_at=timezone.now())
    _bump(
        device,
        "status",
        "revoked_at",
        "revoked_by",
        "revoke_reason",
    )
    ended = _end_device_sessions(device, actor)
    _audit(
        audit_events.DEVICE_REVOKED,
        actor,
        device,
        changes={"status": {"from": old, "to": device.status}},
        metadata={"reason": reason[:300], "sessions_ended": ended},
    )
    return device


@transaction.atomic
def suspend_device(actor: User, device: Device, *, own: bool = False) -> Device:
    device = Device.objects.select_for_update().get(pk=device.pk)
    if device.status != Device.Status.ACTIVE:
        raise Conflict("Only an active device can be suspended.")
    device.status = Device.Status.SUSPENDED
    device.suspended_at = timezone.now()
    device.suspended_by = actor
    _bump(device, "status", "suspended_at", "suspended_by")
    ended = _end_device_sessions(device, actor)
    _audit(
        audit_events.DEVICE_SUSPENDED,
        actor,
        device,
        metadata={"by_owner": own, "sessions_ended": ended},
    )
    return device


@transaction.atomic
def reactivate_device(actor: User, device: Device, identity_check: str) -> Device:
    identity_check = (identity_check or "").strip()
    if len(identity_check) < 10:
        raise ValidationError(
            {"identity_check": ["Record how the person's identity was checked (a short note)."]}
        )
    device = Device.objects.select_for_update().get(pk=device.pk)
    if device.status not in (Device.Status.SUSPENDED, Device.Status.EXPIRED):
        raise Conflict(
            "Only a suspended or expired device can be reactivated. A revoked device must be "
            "registered again."
        )
    owner = device.assigned_user
    if owner is None or not owner.is_active:
        raise Conflict("The device's user is not active.")
    if owner.pk == actor.pk:
        raise PermissionDenied(
            "You cannot reactivate your own device. Ask another Administrator.", "self_reactivation"
        )
    old = device.status
    now = timezone.now()
    device.status = Device.Status.ACTIVE
    device.suspended_at = None
    device.suspended_by = None
    device.lease_expires_at = now + timedelta(days=settings.TCOS_DEVICE_LEASE_DAYS)
    device.last_identity_check = identity_check[:300]
    device.wipe_acknowledged_at = None
    _bump(
        device,
        "status",
        "suspended_at",
        "suspended_by",
        "lease_expires_at",
        "last_identity_check",
        "wipe_acknowledged_at",
    )
    _audit(
        audit_events.DEVICE_REACTIVATED,
        actor,
        device,
        changes={"status": {"from": old, "to": device.status}},
        metadata={"identity_check": identity_check[:300]},
    )
    return device


@transaction.atomic
def extend_lease(actor: User, device: Device, days: int) -> Device:
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= 30:
        raise ValidationError({"days": ["Choose between 1 and 30 days."]})
    device = Device.objects.select_for_update().get(pk=device.pk)
    if device.status != Device.Status.ACTIVE:
        raise Conflict("Only an active device has a lease to extend.")
    base = max(device.lease_expires_at or timezone.now(), timezone.now())
    device.lease_expires_at = base + timedelta(days=days)
    _bump(device, "lease_expires_at")
    _audit(audit_events.DEVICE_LEASE_EXTENDED, actor, device, metadata={"days": days})
    return device


def revoke_all_for_user(user: User, actor: User | None, reason: str) -> int:
    """Used when an account is deactivated: every live device is revoked."""
    count = 0
    live = Device.objects.filter(assigned_user=user).exclude(status=Device.Status.REVOKED)
    for device in live:
        revoke_device(actor or user, device, reason)
        count += 1
    return count


def suspend_own_device(user: User, device_id) -> Device:
    device = Device.objects.filter(pk=device_id, assigned_user=user).first()
    if device is None:
        from django.http import Http404

        raise Http404
    return suspend_device(user, device, own=True)


# --- Quarantine ----------------------------------------------------------------------------


def quarantine_changes(device: Device, changes: list[dict]) -> dict:
    """Hold changes sent by a device that is not allowed to sync. Nothing is applied.

    Resending the same mutation id is harmless: the stored row is returned.
    """
    if device.status == Device.Status.ACTIVE:
        raise Conflict("This device is active; send changes through synchronisation.")
    if not isinstance(changes, list) or not changes or len(changes) > MAX_QUARANTINE_BATCH:
        raise ValidationError({"changes": [f"Send between 1 and {MAX_QUARANTINE_BATCH} changes."]})
    import json
    import uuid

    held = 0
    already = 0
    with transaction.atomic():
        for item in changes:
            if not isinstance(item, dict):
                raise ValidationError({"changes": ["Each change must be an object."]})
            try:
                mutation_id = uuid.UUID(str(item.get("mutation_id")))
            except ValueError as exc:
                raise ValidationError({"changes": ["Each change needs a mutation_id."]}) from exc
            payload = item.get("payload", {})
            if not isinstance(payload, dict) or len(json.dumps(payload)) > MAX_PAYLOAD_BYTES:
                raise ValidationError({"changes": ["A change payload is invalid or too large."]})
            row, created = QuarantinedChange.objects.get_or_create(
                device=device,
                mutation_id=mutation_id,
                defaults={
                    "entity_type": str(item.get("entity_type", ""))[:100],
                    "entity_id": str(item.get("entity_id", ""))[:100],
                    "operation": str(item.get("operation", ""))[:20],
                    "payload": payload,
                    "device_status_at_receipt": device.status,
                },
            )
            held += created
            already += not created
        if held:
            _audit(
                audit_events.QUARANTINE_RECEIVED,
                None,
                device,
                metadata={"held": held, "device_status": device.status},
            )
    return {"held": held, "already_held": already}


def check_reviewer(actor: User, change: QuarantinedChange) -> None:
    """The reviewer must be independent (D-085 #2) and the change still waiting."""
    device = change.device
    if change.review_status != QuarantinedChange.Review.PENDING:
        raise Conflict("This change has already been decided.")
    not_independent = {
        device.assigned_user_id: "the device's own user",
        device.revoked_by_id: "the person who revoked the device",
        device.suspended_by_id: "the person who suspended the device",
        device.registered_by_id: "the person who registered the device",
    }
    if actor.pk in not_independent:
        raise PermissionDenied(
            f"The reviewer must be independent: you are {not_independent[actor.pk]}.",
            "reviewer_not_independent",
        )


def decide_quarantined(actor: User, change: QuarantinedChange, decision: str, note: str):
    """Accept (which applies it, or refuses and keeps it held) or discard a held change."""
    if decision not in ("ACCEPTED", "DISCARDED"):
        raise ValidationError({"decision": ["Choose accepted or discarded."]})
    if decision == "ACCEPTED":
        from apps.sync import quarantine  # sync depends on devices, so import here

        return quarantine.accept(actor, change, note)
    return _discard(actor, change, note)


@transaction.atomic
def _discard(actor: User, change: QuarantinedChange, note: str):
    note = (note or "").strip()
    if not note:
        raise ValidationError({"note": ["Give a reason for the decision."]})
    change = (
        QuarantinedChange.objects.select_for_update().select_related("device").get(pk=change.pk)
    )
    check_reviewer(actor, change)
    change.review_status = QuarantinedChange.Review.DISCARDED
    change.reviewed_by = actor
    change.reviewed_at = timezone.now()
    change.review_note = note[:500]
    change.save(update_fields=["review_status", "reviewed_by", "reviewed_at", "review_note"])
    audit(
        audit_events.QUARANTINE_DECIDED,
        actor=actor,
        object_type="devices.QuarantinedChange",
        object_id=change.pk,
        changes={"review_status": {"from": "PENDING", "to": "DISCARDED"}},
        metadata={
            "device": str(change.device_id),
            "applied": False,
            "original_author": str(change.device.assigned_user_id),
            "approved_by": str(actor.pk),
            "decision": "DISCARDED",
            "change_id": str(change.pk),
            "entity_type": change.entity_type,
            "entity_id": change.entity_id,
        },
    )
    return change


def device_queryset(search: str = "", status: str = "", user_id: str = ""):
    qs = Device.objects.select_related("assigned_user", "registered_by", "revoked_by")
    if search:
        qs = qs.filter(
            Q(name__icontains=search)
            | Q(assigned_user__full_name__icontains=search)
            | Q(assigned_user__username__icontains=search)
        )
    if status:
        qs = qs.filter(status=status)
    if user_id:
        qs = qs.filter(assigned_user_id=user_id)
    return qs.order_by("-registered_at")
