"""What each synchronised record type is: who may receive it, how it is sent, and what a
device may do to it. Online-only data (users, roles, devices, audit, documents, decisions,
sensitive system requests) is simply not listed here."""

from __future__ import annotations

from django.db.models import Q
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.approvals import services as approvals
from apps.approvals.models import GENERAL, ApprovalRequest, Notification
from apps.organisation.models import Department, Position, StaffAssignment
from apps.rbac.permissions import can, filter_queryset

from . import registry
from .outcomes import APPLIED, Outcome, Reject, RequiresOnline

REQUEST_CONTENT = {"title", "description", "amount_tzs", "kind"}
REQUEST_CREATE_FIELDS = REQUEST_CONTENT | {"local_reference"}
# Anything that is a decision, or that only the server may decide. A device that sends one of
# these is not making a mistake the server can quietly fix: it is trying to decide something
# offline, and is told so plainly (Slice 11).
SERVER_ONLY_FIELDS = {
    "approver",
    "approver_id",
    "approvers",
    "assignees",
    "action",
    "decision",
    "decision_comment",
    "decided_at",
    "current_step",
    "route",
    "risk_level",
    "request_number",
    "requester",
    "requester_id",
    "department",
    "department_id",
    "created_offline",
    "origin_device_id",
    "version",
}


# --- Reference data (read only) -------------------------------------------------------------


def _departments(user):
    return filter_queryset(user, "administration", "VIEW", Department.objects.all())


def _positions(user):
    return filter_queryset(user, "administration", "VIEW", Position.objects.all())


def _assignments(user):
    return filter_queryset(
        user,
        "administration",
        "VIEW",
        StaffAssignment.objects.select_related("user"),
    )


def _department_out(d):
    return {
        "id": str(d.pk),
        "code": d.code,
        "name": d.name,
        "description": d.description,
        "parent_id": str(d.parent_id) if d.parent_id else None,
        "is_active": d.is_active,
        "version": d.version,
    }


def _position_out(p):
    return {
        "id": str(p.pk),
        "title": p.title,
        "department_id": str(p.department_id),
        "reports_to_id": str(p.reports_to_id) if p.reports_to_id else None,
        "is_department_head_position": p.is_department_head_position,
        "is_active": p.is_active,
        "version": p.version,
    }


def _assignment_out(a):
    # Names, position and department only. No contact details, username or account state.
    return {
        "id": str(a.pk),
        "user_id": str(a.user_id),
        "full_name": a.user.full_name,
        "position_id": str(a.position_id),
        "department_id": str(a.department_id),
        "is_primary": a.is_primary,
        "start_date": a.start_date.isoformat(),
        "end_date": a.end_date.isoformat() if a.end_date else None,
        "version": a.version,
    }


# --- Approval requests (read; create, edit draft, submit) -----------------------------------


def _requests(user):
    return approvals.visible_requests(user).filter(request_type=GENERAL)


def _request_out(r):
    return {
        "id": str(r.pk),
        "request_number": r.request_number,
        "title": r.title,
        "description": r.description,
        "status": r.status,
        "amount_tzs": r.amount_tzs,
        "risk_level": r.risk_level,
        "kind": (r.payload or {}).get("kind", ""),
        "department_id": str(r.department_id) if r.department_id else None,
        "requester_id": str(r.requester_id),
        "local_reference": r.local_reference,
        "created_offline": r.created_offline,
        "current_step": r.current_step,
        "submitted_at": r.submitted_at.isoformat() if r.submitted_at else None,
        "decided_at": r.decided_at.isoformat() if r.decided_at else None,
        "version": r.version,
    }


def _plain(error: APIException) -> str:
    detail = error.detail

    def flat(value):
        if isinstance(value, dict):
            return " ".join(flat(v) for v in value.values())
        if isinstance(value, list):
            return " ".join(flat(v) for v in value)
        return str(value)

    return flat(detail)


def _guard(function):
    """Turn the service layer's refusals into a plain-language rejection."""

    def run(ctx):
        try:
            return function(ctx)
        except Reject:
            raise
        except PermissionDenied as error:
            raise Reject("not_allowed", _plain(error)) from error
        except ValidationError as error:
            raise Reject("invalid", _plain(error)) from error
        except APIException as error:  # StateConflict and similar
            raise Reject("state", _plain(error)) from error

    return run


def _unknown(fields, allowed):
    extra = sorted(set(fields) - set(allowed))
    if extra:
        raise Reject("invalid", f"These fields cannot be sent from a device: {', '.join(extra)}.")


@_guard
def apply_request(ctx):
    if not can(ctx.user, "approvals", "CREATE"):
        raise Reject("not_allowed", "You no longer have permission to raise requests.")
    fields = ctx.changed_fields
    if set(fields) & SERVER_ONLY_FIELDS:
        raise RequiresOnline(
            "online_only",
            "Approvers, decisions, numbers and risk levels are set by the server, never by a "
            "device. Nothing was changed.",
        )
    if ctx.operation == "ARCHIVE":
        raise RequiresOnline(
            "online_only", "A request is cancelled online, not from a queued change."
        )
    if ctx.operation == "CREATE":
        _unknown(fields, REQUEST_CREATE_FIELDS)
        data = {k: fields[k] for k in REQUEST_CREATE_FIELDS if k in fields}
        data.update(
            created_offline=True,  # server-set: whatever the device says about this is ignored
            origin_device_id=getattr(ctx.device, "pk", None),
            client_created_at=ctx.client_created_at,
        )
        row, _ = approvals.create_draft(ctx.user, data, request_id=ctx.entity_id)
        return Outcome(APPLIED, row.version)

    _unknown(fields, REQUEST_CONTENT | {"status"})
    row = ctx.instance
    if row.requester_id != ctx.user.pk:
        raise Reject("not_requester", "Only the person who raised a request can change it.")
    submitting = False
    if "status" in fields:
        if fields["status"] != "SUBMITTED":
            raise RequiresOnline(
                "online_only",
                "Approving, rejecting, reviewing or cancelling a request is done online only.",
            )
        submitting = True
    content = {k: fields[k] for k in REQUEST_CONTENT if k in fields}
    if content:
        merged = {
            "title": row.title,
            "description": row.description,
            "amount_tzs": row.amount_tzs,
            "kind": (row.payload or {}).get("kind", ""),
            **content,
        }
        approvals.update_draft(ctx.user, row.pk, merged)
    if submitting:
        # The server resolves the approver from the organisation as it is now; any approver
        # the device may have picked is not even part of what can be sent.
        approvals.submit(ctx.user, row.pk, via_sync=True)
    row.refresh_from_db()
    return Outcome(APPLIED, row.version)


# --- Notifications (read; mark read) --------------------------------------------------------


def _notifications(user):
    return Notification.objects.filter(user=user)


def _notification_out(n):
    return {
        "id": str(n.pk),
        "title": n.title,
        "body": n.body,
        "request_id": str(n.request_id) if n.request_id else None,
        "created_at": n.created_at.isoformat(),
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "version": n.version,
    }


@_guard
def apply_notification(ctx):
    if ctx.operation != "UPDATE":
        raise Reject("read_only", "Notifications can only be marked as read.")
    _unknown(ctx.changed_fields, {"read_at"})
    approvals.mark_read(ctx.user, [ctx.instance.pk])
    ctx.instance.refresh_from_db()
    return Outcome(APPLIED, ctx.instance.version)


def register_all() -> None:
    reference = {"offline_read": True, "conflict": registry.SERVER_WINS_MANUAL}
    registry.register(
        registry.Policy(
            entity_type="organisation.Department",
            model=Department,
            classification="INTERNAL",
            scope=_departments,
            serialize=_department_out,
            archived_q=Q(is_archived=True),
            department_of=lambda d: d.pk,
            **reference,
        )
    )
    registry.register(
        registry.Policy(
            entity_type="organisation.Position",
            model=Position,
            classification="INTERNAL",
            scope=_positions,
            serialize=_position_out,
            archived_q=Q(is_archived=True),
            department_of=lambda p: p.department_id,
            **reference,
        )
    )
    registry.register(
        registry.Policy(
            entity_type="organisation.StaffAssignment",
            model=StaffAssignment,
            classification="INTERNAL",
            scope=_assignments,
            serialize=_assignment_out,
            department_of=lambda a: a.department_id,
            **reference,
        )
    )
    registry.register(
        registry.Policy(
            entity_type="approvals.ApprovalRequest",
            model=ApprovalRequest,
            classification="CONFIDENTIAL",
            offline_read=True,
            conflict=registry.SERVER_WINS_MANUAL,
            scope=_requests,
            serialize=_request_out,
            operations=frozenset({"CREATE", "UPDATE"}),
            apply=apply_request,
            loggable=lambda r: r.request_type == GENERAL,
            department_of=lambda r: r.department_id,
        )
    )
    registry.register(
        registry.Policy(
            entity_type="approvals.Notification",
            model=Notification,
            classification="CONFIDENTIAL",
            offline_read=True,
            conflict=registry.FIELD_MERGE,
            scope=_notifications,
            serialize=_notification_out,
            operations=frozenset({"UPDATE"}),
            apply=apply_notification,
            mergeable_fields=frozenset({"read_at"}),
            satisfied=lambda n, fields: set(fields) <= {"read_at"} and n.read_at is not None,
        )
    )
