"""Donor management. Audit entries carry numbers and amounts, never names or contact details."""

from datetime import date

from django.db import transaction
from django.db.models import Q, Sum
from django.db.models.functions import Coalesce
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.exceptions import ValidationError as ApiValidationError

from apps.audit import events
from apps.audit.service import record as audit
from apps.rbac.permissions import can

from .models import Communication, Contribution, Donor, DonorsSequence, Pledge

CONSENT_KINDS = ("IMPACT_REPORT", "APPEAL")  # outreach, not a reply to a gift


def _invalid(field, message):
    raise ApiValidationError({field: [message]})


def _need(user, action):
    if not can(user, "donors", action):
        raise PermissionDenied("You do not have permission to do this.")


def _number(prefix, width, per_year=True):
    key = f"{prefix}-{timezone.now().year}" if per_year else prefix
    DonorsSequence.objects.bulk_create([DonorsSequence(key=key)], ignore_conflicts=True)
    row = DonorsSequence.objects.select_for_update().get(key=key)
    row.last_value += 1
    row.save(update_fields=["last_value"])
    return f"{key}-{row.last_value:0{width}d}"


def _log(event, actor, object_type, object_id, **meta):
    audit(event, actor=actor, object_type=object_type, object_id=object_id, metadata=meta)


def _text(value, field, maximum, required=False, minimum=0):
    value = (value or "").strip()
    if required and not value:
        _invalid(field, "This is required.")
    if minimum and value and len(value) < minimum:
        _invalid(field, f"Write at least {minimum} characters.")
    return value[:maximum]


# --- Donors ----------------------------------------------------------------------------------


def donors_queryset(params):
    qs = Donor.objects.all()
    if q := (params.get("q") or "").strip():
        qs = qs.filter(Q(name__icontains=q) | Q(number__icontains=q) | Q(country__icontains=q))
    if params.get("archived") != "1":
        qs = qs.filter(is_archived=False)
    return qs


_DONOR_FIELDS = (
    ("name", 160),
    ("contact_person", 160),
    ("email", 160),
    ("phone", 40),
    ("country", 80),
    ("address", 300),
    ("notes", 1000),
)


@transaction.atomic
def add_donor(actor, data) -> Donor:
    _need(actor, "CREATE")
    name = _text(data["name"], "name", 160, required=True)
    if Donor.objects.filter(name__iexact=name, kind=data["kind"]).exists():
        _invalid("name", "There is already a donor with that name and type.")
    consent = bool(data.get("consent_to_contact"))
    donor = Donor.objects.create(
        number=_number("DON", 4, per_year=False),
        kind=data["kind"],
        name=name,
        **{f: _text(data.get(f), f, m) for f, m in _DONOR_FIELDS if f != "name"},
        consent_to_contact=consent,
        consent_recorded_on=date.today() if consent else None,
        prefers_anonymity=bool(data.get("prefers_anonymity")),
        created_by=actor,
    )
    _log(events.DONOR_ADDED, actor, "donors.Donor", donor.pk, number=donor.number, kind=donor.kind)
    return donor


@transaction.atomic
def change_donor(actor, donor, data) -> Donor:
    _need(actor, "EDIT")
    donor = Donor.objects.select_for_update().get(pk=donor.pk)
    changed = []
    for field, maximum in _DONOR_FIELDS:
        if field in data:
            setattr(donor, field, _text(data[field], field, maximum, required=field == "name"))
            changed.append(field)
    if (
        "consent_to_contact" in data
        and bool(data["consent_to_contact"]) != donor.consent_to_contact
    ):
        donor.consent_to_contact = bool(data["consent_to_contact"])
        donor.consent_recorded_on = date.today()
        changed += ["consent_to_contact", "consent_recorded_on"]
    for flag in ("prefers_anonymity", "is_archived"):
        if flag in data:
            setattr(donor, flag, bool(data[flag]))
            changed.append(flag)
    if changed:
        donor.save(update_fields=changed)
        _log(
            events.DONOR_CHANGED,
            actor,
            "donors.Donor",
            donor.pk,
            number=donor.number,
            fields=sorted(set(changed)),
        )
    return donor


# --- Pledges ---------------------------------------------------------------------------------


def _purpose(data):
    restricted = bool(data.get("restricted"))
    purpose = _text(data.get("designated_purpose"), "designated_purpose", 200)
    if restricted and len(purpose) < 3:
        _invalid("designated_purpose", "A restricted gift must say what it is designated for.")
    return restricted, purpose if restricted else ""


@transaction.atomic
def record_pledge(actor, data) -> Pledge:
    _need(actor, "CREATE")
    donor = Donor.objects.filter(pk=data["donor"], is_archived=False).first()
    if donor is None:
        _invalid("donor", "Choose a donor.")
    if data.get("due_date") and data["due_date"] < data["pledged_on"]:
        _invalid("due_date", "The due date cannot be before the pledge date.")
    restricted, purpose = _purpose(data)
    pledge = Pledge.objects.create(
        number=_number("PLG", 4),
        donor=donor,
        amount_tzs=data["amount_tzs"],
        pledged_on=data["pledged_on"],
        due_date=data.get("due_date"),
        restricted=restricted,
        designated_purpose=purpose,
        recorded_by=actor,
    )
    _log(
        events.DONOR_PLEDGE_RECORDED,
        actor,
        "donors.Pledge",
        pledge.pk,
        number=pledge.number,
        donor=donor.number,
        amount_tzs=pledge.amount_tzs,
    )
    return pledge


@transaction.atomic
def cancel_pledge(actor, pledge_id, reason) -> Pledge:
    _need(actor, "EDIT")
    pledge = Pledge.objects.select_for_update().get(pk=pledge_id)
    if pledge.status != "OPEN":
        _invalid("pledge", "This pledge is already cancelled.")
    pledge.cancel_reason = _text(reason, "reason", 300, required=True, minimum=10)
    pledge.status = "CANCELLED"
    pledge.save(update_fields=["status", "cancel_reason"])
    _log(events.DONOR_PLEDGE_CANCELLED, actor, "donors.Pledge", pledge.pk, number=pledge.number)
    return pledge


def pledge_received(pledge) -> int:
    return pledge.contributions.filter(status="CONFIRMED").aggregate(
        t=Coalesce(Sum("amount_tzs"), 0)
    )["t"]


# --- Contributions ---------------------------------------------------------------------------


@transaction.atomic
def record_contribution(actor, data) -> Contribution:
    _need(actor, "CREATE")
    donor = Donor.objects.filter(pk=data["donor"], is_archived=False).first()
    if donor is None:
        _invalid("donor", "Choose a donor.")
    if data["received_on"] > date.today():
        _invalid("received_on", "The date received cannot be in the future.")
    pledge = None
    if data.get("pledge"):
        pledge = Pledge.objects.filter(pk=data["pledge"], donor=donor, status="OPEN").first()
        if pledge is None:
            _invalid("pledge", "Choose an open pledge from this donor.")
    restricted, purpose = _purpose(data)
    if pledge is not None and pledge.restricted:
        restricted, purpose = True, pledge.designated_purpose
    contribution = Contribution.objects.create(
        number=_number("GFT", 4),
        donor=donor,
        pledge=pledge,
        amount_tzs=data["amount_tzs"],
        received_on=data["received_on"],
        method=_text(data.get("method"), "method", 60),
        restricted=restricted,
        designated_purpose=purpose,
        recorded_by=actor,
    )
    _log(
        events.DONOR_CONTRIBUTION_RECORDED,
        actor,
        "donors.Contribution",
        contribution.pk,
        number=contribution.number,
        donor=donor.number,
        amount_tzs=contribution.amount_tzs,
        restricted=restricted,
    )
    return contribution


@transaction.atomic
def void_contribution(actor, contribution_id, reason) -> Contribution:
    _need(actor, "EDIT")
    row = Contribution.objects.select_for_update().get(pk=contribution_id)
    if row.status != "RECORDED":
        _invalid(
            "contribution",
            "Only a gift not yet sent to Finance can be voided. Confirmed money is corrected "
            "in Finance by a reversal.",
        )
    row.void_reason = _text(reason, "reason", 300, required=True, minimum=10)
    row.status = "VOIDED"
    row.save(update_fields=["status", "void_reason"])
    _log(events.DONOR_CONTRIBUTION_VOIDED, actor, "donors.Contribution", row.pk, number=row.number)
    return row


def check_income_link(contribution_id, amount_tzs) -> Contribution:
    """Called by Finance before it raises an income request for a gift."""
    row = Contribution.objects.select_for_update().filter(pk=contribution_id).first()
    if row is None:
        _invalid("contribution", "That gift does not exist.")
    if row.status != "RECORDED":
        _invalid(
            "contribution",
            f"{row.number} is {row.get_status_display().lower()}; income cannot be linked.",
        )
    if row.amount_tzs != amount_tzs:
        _invalid(
            "amount_tzs",
            f"The gift {row.number} is TZS {row.amount_tzs:,}. The income must be the same amount.",
        )
    return row


def link_income_request(contribution, request, actor):
    contribution.status = "AWAITING"
    contribution.income_request = request.pk
    contribution.save(update_fields=["status", "income_request"])
    _log(
        events.DONOR_CONTRIBUTION_LINKED,
        actor,
        "donors.Contribution",
        contribution.pk,
        number=contribution.number,
        request_number=request.request_number,
    )


def income_posted(request, entry, approver):
    row = (
        Contribution.objects.select_for_update()
        .filter(pk=request.payload.get("contribution_id"))
        .first()
    )
    if row is None:
        return
    row.status = "CONFIRMED"
    row.ledger_entry_number = entry.number
    row.save(update_fields=["status", "ledger_entry_number"])
    _log(
        events.DONOR_CONTRIBUTION_CONFIRMED,
        approver,
        "donors.Contribution",
        row.pk,
        number=row.number,
        ledger_entry=entry.number,
    )


def income_closed(request, actor):
    """The income was refused or withdrawn: the gift goes back to waiting for Finance."""
    row = (
        Contribution.objects.select_for_update()
        .filter(pk=request.payload.get("contribution_id"))
        .first()
    )
    if row is None or row.status != "AWAITING":
        return
    row.status = "RECORDED"
    row.income_request = None
    row.save(update_fields=["status", "income_request"])
    _log(
        events.DONOR_CONTRIBUTION_RELEASED, actor, "donors.Contribution", row.pk, number=row.number
    )


def contributions_queryset(params):
    qs = Contribution.objects.select_related("donor", "pledge")
    for f in ("donor", "status"):
        if params.get(f):
            qs = qs.filter(**{f"{f}_id" if f == "donor" else f: params[f]})
    return qs


# --- Communications --------------------------------------------------------------------------


@transaction.atomic
def log_communication(actor, data) -> Communication:
    _need(actor, "CREATE")
    donor = Donor.objects.filter(pk=data["donor"]).first()
    if donor is None:
        _invalid("donor", "Choose a donor.")
    if data["kind"] in CONSENT_KINDS and not donor.consent_to_contact:
        _invalid(
            "kind",
            "This donor has not agreed to be contacted with reports or appeals. Record their "
            "consent first.",
        )
    contribution = None
    if data.get("contribution"):
        contribution = Contribution.objects.filter(pk=data["contribution"], donor=donor).first()
        if contribution is None:
            _invalid("contribution", "Choose a gift from this donor.")
    if data["sent_on"] > date.today():
        _invalid("sent_on", "The date cannot be in the future.")
    row = Communication.objects.create(
        donor=donor,
        contribution=contribution,
        kind=data["kind"],
        channel=data["channel"],
        sent_on=data["sent_on"],
        summary=_text(data["summary"], "summary", 500, required=True),
        recorded_by=actor,
    )
    _log(
        events.DONOR_COMMUNICATION_LOGGED,
        actor,
        "donors.Communication",
        row.pk,
        donor=donor.number,
        kind=row.kind,
    )
    return row


# --- Summary ---------------------------------------------------------------------------------


def summary(year: int) -> dict:
    confirmed = Contribution.objects.filter(status="CONFIRMED", received_on__year=year)

    def total(qs):
        return qs.aggregate(t=Coalesce(Sum("amount_tzs"), 0))["t"]

    open_pledges = Pledge.objects.filter(status="OPEN").prefetch_related("contributions")
    outstanding = 0
    overdue = 0
    today = date.today()
    for pledge in open_pledges:
        left = max(pledge.amount_tzs - pledge_received(pledge), 0)
        outstanding += left
        if left and pledge.due_date and pledge.due_date < today:
            overdue += 1
    return {
        "year": year,
        "confirmed_tzs": total(confirmed),
        "restricted_tzs": total(confirmed.filter(restricted=True)),
        "unrestricted_tzs": total(confirmed.filter(restricted=False)),
        "gifts_confirmed": confirmed.count(),
        "gifts_waiting_for_finance": Contribution.objects.filter(
            status__in=["RECORDED", "AWAITING"]
        ).count(),
        "pledges_outstanding_tzs": outstanding,
        "pledges_overdue": overdue,
        "donors": Donor.objects.filter(is_archived=False).count(),
        "note": "Only gifts verified and posted in Finance count as confirmed.",
    }
