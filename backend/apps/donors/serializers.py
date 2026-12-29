from rest_framework import serializers

from . import services


class DonorInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["INDIVIDUAL", "ORGANISATION"])
    name = serializers.CharField(max_length=160)
    contact_person = serializers.CharField(max_length=160, required=False, allow_blank=True)
    email = serializers.CharField(max_length=160, required=False, allow_blank=True)
    phone = serializers.CharField(max_length=40, required=False, allow_blank=True)
    country = serializers.CharField(max_length=80, required=False, allow_blank=True)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    notes = serializers.CharField(max_length=1000, required=False, allow_blank=True)
    consent_to_contact = serializers.BooleanField(required=False)
    prefers_anonymity = serializers.BooleanField(required=False)


class DonorChangeInput(DonorInput):
    is_archived = serializers.BooleanField(required=False)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        for f in self.fields.values():
            f.required = False


class _Purpose(serializers.Serializer):
    restricted = serializers.BooleanField(required=False)
    designated_purpose = serializers.CharField(max_length=200, required=False, allow_blank=True)


class PledgeInput(_Purpose):
    donor = serializers.UUIDField()
    amount_tzs = serializers.IntegerField(min_value=1, max_value=100_000_000_000)
    pledged_on = serializers.DateField()
    due_date = serializers.DateField(required=False, allow_null=True)


class ContributionInput(_Purpose):
    donor = serializers.UUIDField()
    pledge = serializers.UUIDField(required=False, allow_null=True)
    amount_tzs = serializers.IntegerField(min_value=1, max_value=100_000_000_000)
    received_on = serializers.DateField()
    method = serializers.CharField(max_length=60, required=False, allow_blank=True)


class ReasonInput(serializers.Serializer):
    reason = serializers.CharField(max_length=300)


class CommunicationInput(serializers.Serializer):
    donor = serializers.UUIDField()
    contribution = serializers.UUIDField(required=False, allow_null=True)
    kind = serializers.ChoiceField(
        choices=["THANK_YOU", "RECEIPT", "IMPACT_REPORT", "APPEAL", "OTHER"]
    )
    channel = serializers.ChoiceField(choices=["EMAIL", "PHONE", "LETTER", "VISIT", "SMS", "OTHER"])
    sent_on = serializers.DateField()
    summary = serializers.CharField(max_length=500)


def donor(d, full=False) -> dict:
    row = {
        "id": str(d.pk),
        "number": d.number,
        "kind": d.kind,
        "kind_label": d.get_kind_display(),
        "name": d.name,
        "country": d.country,
        "prefers_anonymity": d.prefers_anonymity,
        "consent_to_contact": d.consent_to_contact,
        "is_archived": d.is_archived,
    }
    if full:
        row |= {
            "contact_person": d.contact_person,
            "email": d.email,
            "phone": d.phone,
            "address": d.address,
            "notes": d.notes,
            "consent_recorded_on": d.consent_recorded_on.isoformat()
            if d.consent_recorded_on
            else None,
        }
    return row


def pledge(p) -> dict:
    received = services.pledge_received(p)
    return {
        "id": str(p.pk),
        "number": p.number,
        "donor": {"id": str(p.donor_id), "name": p.donor.name, "number": p.donor.number},
        "amount_tzs": p.amount_tzs,
        "received_tzs": received,
        "outstanding_tzs": max(p.amount_tzs - received, 0) if p.status == "OPEN" else 0,
        "pledged_on": p.pledged_on.isoformat(),
        "due_date": p.due_date.isoformat() if p.due_date else None,
        "restricted": p.restricted,
        "designated_purpose": p.designated_purpose,
        "status": p.status,
        "status_label": p.get_status_display(),
        "cancel_reason": p.cancel_reason,
    }


def contribution(c) -> dict:
    return {
        "id": str(c.pk),
        "number": c.number,
        "donor": {"id": str(c.donor_id), "name": c.donor.name, "number": c.donor.number},
        "pledge": c.pledge.number if c.pledge_id else None,
        "amount_tzs": c.amount_tzs,
        "received_on": c.received_on.isoformat(),
        "method": c.method,
        "restricted": c.restricted,
        "designated_purpose": c.designated_purpose,
        "status": c.status,
        "status_label": c.get_status_display(),
        "income_request_id": str(c.income_request) if c.income_request else None,
        "ledger_entry_number": c.ledger_entry_number,
        "void_reason": c.void_reason,
    }


def communication(m) -> dict:
    return {
        "id": str(m.pk),
        "kind": m.kind,
        "kind_label": m.get_kind_display(),
        "channel": m.channel,
        "sent_on": m.sent_on.isoformat(),
        "summary": m.summary,
        "contribution": m.contribution.number if m.contribution_id else None,
        "recorded_by": m.recorded_by.full_name,
    }
