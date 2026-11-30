"""The designated Board representative (D-098).

A Board Member formally designated, with effective dates, to act for the Board in accountability
steps that must not rest on the Executive Director alone, such as approving the Executive
Director's own two-factor reset. Designations are made and ended only by approved Approval
Centre requests; this module holds the rules and the functions those requests run.
"""

from __future__ import annotations

from datetime import date

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.audit import events as audit_events
from apps.audit.service import record as audit

from .models import BoardRepresentative, User

BOARD_ROLE = "BOARD_MEMBER"
ED_ROLE = "EXECUTIVE_DIRECTOR"


def _active_filter(today: date) -> Q:
    return Q(ended_at__isnull=True, effective_from__lte=today) & (
        Q(effective_to__isnull=True) | Q(effective_to__gte=today)
    )


def active_designations(today: date | None = None):
    return BoardRepresentative.objects.filter(_active_filter(today or timezone.localdate()))


def is_active_representative(user: User) -> bool:
    if not (user and user.pk):
        return False
    return active_designations().filter(user=user).exists()


def holds_role_code(user: User, code: str) -> bool:
    from apps.rbac.models import UserRole

    today = timezone.localdate()
    rows = UserRole.objects.filter(
        user=user, role__code=code, role__is_active=True, revoked_at__isnull=True
    )
    rows = rows.filter(Q(valid_from__isnull=True) | Q(valid_from__lte=today))
    return rows.filter(Q(valid_to__isnull=True) | Q(valid_to__gte=today)).exists()


def representative_users(exclude=()) -> list[User]:
    """Active designated representatives who are still active Board Members."""
    rows = active_designations().select_related("user").exclude(user_id__in=list(exclude))
    people = {}
    for row in rows:
        user = row.user
        if user.status == User.Status.ACTIVE and holds_role_code(user, BOARD_ROLE):
            people[user.pk] = user
    return list(people.values())


def _invalid(field: str, message: str):
    raise ValidationError({field: [message]})


def check_overlap(kind: str, start: date, end: date | None, exclude_pk=None) -> None:
    rows = BoardRepresentative.objects.filter(kind=kind, ended_at__isnull=True)
    if exclude_pk:
        rows = rows.exclude(pk=exclude_pk)
    for row in rows:
        row_end = row.effective_to or date.max
        this_end = end or date.max
        if start <= row_end and row.effective_from <= this_end:
            _invalid(
                "effective_from",
                "Another designation of this kind already covers part of these dates. "
                "End it first.",
            )


def check_designee(user: User) -> None:
    if user.status != User.Status.ACTIVE:
        _invalid("user", "This person's account is not active.")
    if not holds_role_code(user, BOARD_ROLE):
        _invalid("user", "Only a current Board Member can be the Board representative.")
    if holds_role_code(user, ED_ROLE):
        _invalid("user", "The Executive Director cannot be the Board representative.")


@transaction.atomic
def apply_designation(*, request_number, requester, approver, payload) -> BoardRepresentative:
    user = User.objects.get(pk=payload["user_id"])
    check_designee(user)
    start = date.fromisoformat(payload["effective_from"])
    end = date.fromisoformat(payload["effective_to"]) if payload.get("effective_to") else None
    check_overlap(payload["kind"], start, end)
    row = BoardRepresentative.objects.create(
        user=user,
        kind=payload["kind"],
        effective_from=start,
        effective_to=end,
        reason=payload["reason"][:500],
        request_number=request_number,
        designated_by=requester,
        approved_by=approver,
    )
    audit(
        audit_events.BOARD_REP_DESIGNATED,
        actor=approver,
        object_type="accounts.BoardRepresentative",
        object_id=row.pk,
        metadata={
            "person": user.username,
            "kind": row.kind,
            "effective_from": start.isoformat(),
            "effective_to": end.isoformat() if end else None,
            "request_number": request_number,
            "requested_by": requester.username,
        },
    )
    return row


@transaction.atomic
def apply_end(*, request_number, requester, approver, payload) -> BoardRepresentative:
    row = BoardRepresentative.objects.select_for_update().get(pk=payload["designation_id"])
    if row.ended_at is not None:
        _invalid("designation", "This designation has already ended.")
    row.ended_at = timezone.now()
    row.ended_by = approver
    row.end_reason = payload["reason"][:500]
    row.end_request_number = request_number
    row.save(update_fields=["ended_at", "ended_by", "end_reason", "end_request_number"])
    audit(
        audit_events.BOARD_REP_ENDED,
        actor=approver,
        object_type="accounts.BoardRepresentative",
        object_id=row.pk,
        metadata={
            "person": row.user.username,
            "kind": row.kind,
            "request_number": request_number,
            "requested_by": requester.username,
        },
    )
    return row


def designation_out(row: BoardRepresentative, today: date | None = None) -> dict:
    today = today or timezone.localdate()
    if row.ended_at is not None:
        state = "ENDED"
    elif row.effective_from > today:
        state = "SCHEDULED"
    elif row.effective_to is not None and row.effective_to < today:
        state = "EXPIRED"
    else:
        state = "ACTIVE"
    return {
        "id": str(row.pk),
        "person": {"id": str(row.user_id), "full_name": row.user.full_name},
        "kind": row.kind,
        "kind_label": row.get_kind_display(),
        "state": state,
        "effective_from": row.effective_from,
        "effective_to": row.effective_to,
        "reason": row.reason,
        "request_number": row.request_number,
        "approved_by": row.approved_by.full_name,
        "ended_at": row.ended_at,
        "end_reason": row.end_reason,
    }
