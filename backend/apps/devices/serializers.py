"""Plain-dict output and input checks for the device API. No secrets: the public key is shown
only as a short fingerprint, and enrolment codes are never returned after issue."""

import hashlib

from rest_framework import serializers

from .models import Device, QuarantinedChange


class RegisterSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)
    device_type = serializers.ChoiceField(choices=Device.Type.values)
    assigned_user = serializers.UUIDField(required=False, allow_null=True, default=None)


class RenameSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120)


class ReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class IdentityCheckSerializer(serializers.Serializer):
    identity_check = serializers.CharField(max_length=300)


class LeaseSerializer(serializers.Serializer):
    days = serializers.IntegerField(min_value=1, max_value=30)


class EnrolSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    public_key = serializers.CharField(max_length=400)
    signature = serializers.CharField(max_length=200)


class ChallengeSerializer(serializers.Serializer):
    device_id = serializers.UUIDField()


class ProofSerializer(serializers.Serializer):
    device_id = serializers.UUIDField()
    challenge_id = serializers.UUIDField()
    signature = serializers.CharField(max_length=200)
    wiped = serializers.BooleanField(required=False, default=False)


class QuarantineSendSerializer(ProofSerializer):
    changes = serializers.ListField(child=serializers.DictField(), allow_empty=False)


class DecisionSerializer(serializers.Serializer):
    decision = serializers.ChoiceField(choices=["ACCEPTED", "DISCARDED"])
    note = serializers.CharField(max_length=500)


def fingerprint(device: Device) -> str:
    if not device.public_key:
        return ""
    return hashlib.sha256(device.public_key.encode()).hexdigest()[:16]


def _person(user):
    return (
        {"id": str(user.pk), "full_name": user.full_name, "username": user.username}
        if user
        else None
    )


def device_out(device: Device) -> dict:
    return {
        "id": str(device.pk),
        "name": device.name,
        "device_type": device.device_type,
        "status": device.status,
        "trust_level": device.trust_level,
        "assigned_user": _person(device.assigned_user),
        "registered_by": _person(device.registered_by),
        "registered_at": device.registered_at,
        "enrolled_at": device.enrolled_at,
        "last_seen_at": device.last_seen_at,
        "last_sync_at": device.last_sync_at,
        "lease_expires_at": device.lease_expires_at,
        "suspended_at": device.suspended_at,
        "revoked_at": device.revoked_at,
        "revoked_by": _person(device.revoked_by),
        "revoke_reason": device.revoke_reason,
        "wipe_acknowledged_at": device.wipe_acknowledged_at,
        "key_fingerprint": fingerprint(device),
        "version": device.version,
    }


def own_device_out(device: Device) -> dict:
    """What a user sees about their own devices."""
    return {
        "id": str(device.pk),
        "name": device.name,
        "device_type": device.device_type,
        "status": device.status,
        "last_seen_at": device.last_seen_at,
        "lease_expires_at": device.lease_expires_at,
    }


def quarantine_out(row: QuarantinedChange) -> dict:
    return {
        "id": str(row.pk),
        "device": {"id": str(row.device_id), "name": row.device.name},
        "entity_type": row.entity_type,
        "entity_id": row.entity_id,
        "operation": row.operation,
        "device_status_at_receipt": row.device_status_at_receipt,
        "received_at": row.received_at,
        "review_status": row.review_status,
        "reviewed_by": _person(row.reviewed_by),
        "reviewed_at": row.reviewed_at,
        "review_note": row.review_note,
        "applied_at": row.applied_at,
        "payload": row.payload,
    }
