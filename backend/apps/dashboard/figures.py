"""Two-person verification of the institutional reference figures (D-097).

The four figures (children, residential, outreach, employees) stay "reference, not verified"
until the Executive Director AND an independent reviewer, two different people, have each
verified them separately and in writing. Both verifications, who made them and when are kept.
Changing a value voids both, so a verified label always matches the number shown.
"""

from __future__ import annotations

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.accounts import board
from apps.accounts.models import User
from apps.audit import events as audit_events
from apps.audit.service import record as audit
from apps.core.models import ReferenceFigure, ReferenceFigureVerification

ED = ReferenceFigureVerification.Capacity.EXECUTIVE_DIRECTOR
REVIEWER = ReferenceFigureVerification.Capacity.INDEPENDENT_REVIEWER
# The independent reviewer comes from outside management: a Board Member (D-097) or a
# formally appointed Independent Auditor (D-120). Either may not review a figure they
# personally prepared (``last_changed_by``), and neither may be the Executive Director.
REVIEWER_ROLES = ("BOARD_MEMBER", "INDEPENDENT_AUDITOR")
ED_ROLE = "EXECUTIVE_DIRECTOR"


def _invalid(field: str, message: str):
    raise ValidationError({field: [message]})


def live_verifications(figure: ReferenceFigure):
    return [v for v in figure.verifications.select_related("verified_by") if v.voided_at is None]


def capacities_open_to(user: User, figure: ReferenceFigure) -> list[str]:
    """Which verification this person may still give for the figure."""
    live = live_verifications(figure)
    taken = {v.capacity for v in live}
    verifiers = {v.verified_by_id for v in live}
    if user.pk in verifiers or user.status != User.Status.ACTIVE:
        return []
    options = []
    if ED not in taken and board.holds_role_code(user, ED_ROLE):
        options.append(ED)
    if (
        REVIEWER not in taken
        and any(board.holds_role_code(user, code) for code in REVIEWER_ROLES)
        and not board.holds_role_code(user, ED_ROLE)
        and figure.last_changed_by_id != user.pk
    ):
        options.append(REVIEWER)
    return options


def figure_out(figure: ReferenceFigure, viewer: User | None = None) -> dict:
    live = live_verifications(figure)
    return {
        "key": figure.key,
        "label": figure.label,
        "value": figure.value,
        "is_verified": figure.is_verified,
        "verified_at": figure.verified_at,
        "verifications": [
            {
                "capacity": v.capacity,
                "capacity_label": v.get_capacity_display(),
                "by": v.verified_by.full_name,
                "at": v.verified_at,
                "evidence": v.evidence,
                "value": v.value,
            }
            for v in live
        ],
        "waiting_for": [
            label
            for cap, label in ((ED, "Executive Director"), (REVIEWER, "Independent reviewer"))
            if cap not in {v.capacity for v in live}
        ],
        "can_verify_as": capacities_open_to(viewer, figure) if viewer else [],
    }


def list_figures(viewer: User) -> list[dict]:
    return [figure_out(f, viewer) for f in ReferenceFigure.objects.order_by("key")]


@transaction.atomic
def verify(actor: User, key: str, evidence: str, password: str | None) -> ReferenceFigure:
    figure = ReferenceFigure.objects.select_for_update().get(pk=key)
    evidence = (evidence or "").strip()
    if len(evidence) < 15:
        _invalid("evidence", "Say what you checked this against (for example the register).")
    if not password or not actor.check_password(password):
        _invalid("password", "Enter your password to confirm this verification.")
    options = capacities_open_to(actor, figure)
    if not options:
        raise PermissionDenied(
            "You cannot verify this figure: it needs the Executive Director and a different, "
            "independent reviewer (a Board Member who did not change the number).",
            "cannot_verify",
        )
    capacity = options[0]
    ReferenceFigureVerification.objects.create(
        figure=figure,
        capacity=capacity,
        value=figure.value,
        verified_by=actor,
        evidence=evidence[:500],
    )
    complete = {v.capacity for v in live_verifications(figure)} == {ED, REVIEWER}
    if complete:
        figure.is_verified = True
        figure.verified_by = actor
        figure.verified_at = timezone.now()
        figure.save(update_fields=["is_verified", "verified_by", "verified_at"])
    audit(
        audit_events.REFERENCE_FIGURE_VERIFIED,
        actor=actor,
        object_type="core.ReferenceFigure",
        object_id=figure.key,
        metadata={
            "capacity": capacity,
            "value": figure.value,
            "fully_verified": complete,
            "evidence": evidence[:300],
        },
    )
    return figure


@transaction.atomic
def change_value(actor: User, key: str, value: int, reason: str) -> ReferenceFigure:
    """Correct a figure. Any earlier verification is voided, because it was of another number."""
    figure = ReferenceFigure.objects.select_for_update().get(pk=key)
    reason = (reason or "").strip()
    if len(reason) < 10:
        _invalid("reason", "Say why the number is changing.")
    if value < 0 or value > 1_000_000:
        _invalid("value", "Enter a sensible whole number.")
    if value == figure.value:
        _invalid("value", "This is already the number.")
    old = figure.value
    voided = 0
    now = timezone.now()
    for row in live_verifications(figure):
        row.voided_at = now
        row.void_reason = "The number was changed."
        row.save(update_fields=["voided_at", "void_reason"])
        voided += 1
    figure.value = value
    figure.is_verified = False
    figure.verified_by = None
    figure.verified_at = None
    figure.last_changed_by = actor
    figure.save()
    audit(
        audit_events.REFERENCE_FIGURE_CHANGED,
        actor=actor,
        object_type="core.ReferenceFigure",
        object_id=figure.key,
        changes={"value": {"from": old, "to": value}},
        metadata={"reason": reason[:300], "verifications_voided": voided},
    )
    return figure
