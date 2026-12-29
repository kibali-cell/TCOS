"""Shapes sent to the client. Input serializers carry content only; never authority."""

from rest_framework import serializers

from . import limits
from .models import (
    BOARD_REP_DESIGNATION,
    CHILD_ADMISSION,
    CHILD_EXIT,
    EMPLOYMENT_TERMINATION,
    FINANCE_DELEGATION_CHANGE,
    FINANCE_PAYMENT,
    GRADE_SCALE_CHANGE,
    LEAVE_REQUEST,
    OPEN_STATUSES,
    ORDER_VARIANCE,
    PROJECT_CLOSURE,
    PROJECT_START,
    PURCHASE_REQUISITION,
    QUOTATION_EXCEPTION,
    ROLE_GRANT,
    STOCK_ADJUSTMENT,
    TWO_FACTOR_RESET,
    TZS_LIMITS_CHANGE,
)

TYPE_LABELS = {
    "GENERAL": "General request",
    ROLE_GRANT: "Sensitive role grant",
    TZS_LIMITS_CHANGE: "TZS limits change",
    BOARD_REP_DESIGNATION: "Board representative",
    TWO_FACTOR_RESET: "Two-factor reset",
    CHILD_ADMISSION: "Child admission",
    CHILD_EXIT: "Child exit or reintegration",
    FINANCE_PAYMENT: "Payment, income, transfer or reversal",
    LEAVE_REQUEST: "Leave request",
    EMPLOYMENT_TERMINATION: "Employer-initiated termination",
    PURCHASE_REQUISITION: "Purchase requisition",
    STOCK_ADJUSTMENT: "Stock adjustment",
    ORDER_VARIANCE: "Purchase order above tolerance",
    PROJECT_START: "Project start",
    PROJECT_CLOSURE: "Project closure",
    QUOTATION_EXCEPTION: "Quotation exception (emergency or sole source)",
    FINANCE_DELEGATION_CHANGE: "Payment approval structure",
    GRADE_SCALE_CHANGE: "Grading scale",
}


class DraftSerializer(serializers.Serializer):
    id = serializers.UUIDField(required=False)  # idempotency key from a device
    title = serializers.CharField(max_length=200)
    description = serializers.CharField(required=False, allow_blank=True, max_length=5000)
    amount_tzs = serializers.IntegerField(required=False, allow_null=True, min_value=0)
    kind = serializers.CharField(required=False, allow_blank=True, max_length=40)
    local_reference = serializers.CharField(required=False, allow_blank=True, max_length=60)
    created_offline = serializers.BooleanField(required=False)
    origin_device_id = serializers.UUIDField(required=False, allow_null=True)
    client_created_at = serializers.DateTimeField(required=False, allow_null=True)


class CommentSerializer(serializers.Serializer):
    comment = serializers.CharField(required=False, allow_blank=True, max_length=3000)


class DecisionSerializer(CommentSerializer):
    password = serializers.CharField(required=False, allow_blank=True, write_only=True)
    code = serializers.CharField(required=False, allow_blank=True, write_only=True)


class RoleGrantSerializer(serializers.Serializer):
    user = serializers.UUIDField()
    role = serializers.UUIDField()
    department = serializers.UUIDField(required=False, allow_null=True)
    valid_from = serializers.DateField(required=False, allow_null=True)
    valid_to = serializers.DateField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=1000)


class TwoFactorResetSerializer(serializers.Serializer):
    user = serializers.UUIDField()
    identity_check = serializers.CharField(max_length=500)
    reason = serializers.CharField(max_length=1000)


class BoardRepSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["DESIGNATE", "END"])
    user = serializers.UUIDField(required=False, allow_null=True)
    kind = serializers.ChoiceField(choices=["PRIMARY", "ALTERNATE"], required=False)
    effective_from = serializers.DateField(required=False, allow_null=True)
    effective_to = serializers.DateField(required=False, allow_null=True)
    designation = serializers.UUIDField(required=False, allow_null=True)
    reason = serializers.CharField(max_length=1000)


class TzsProposalSerializer(serializers.Serializer):
    low_max = serializers.IntegerField(min_value=0)
    medium_max = serializers.IntegerField(min_value=1)
    always_high = serializers.ListField(child=serializers.CharField(), required=False)
    reason = serializers.CharField(max_length=500)


class DelegationProposalSerializer(serializers.Serializer):
    # The owner's proposed structure is the default (D-148): still only a proposal.
    tier1_max = serializers.IntegerField(min_value=0, default=200_000)
    tier2_max = serializers.IntegerField(min_value=1, default=2_000_000)
    tier3_max = serializers.IntegerField(min_value=2, default=10_000_000)
    reason = serializers.CharField(max_length=500)


def _person(user):
    return {"id": str(user.pk), "name": user.full_name or user.username} if user else None


def _route_state(request, entry):
    order = entry["order"]
    if request.status == "APPROVED":
        return "done"
    if request.status in OPEN_STATUSES:
        if order < request.current_step:
            return "done"
        return "current" if order == request.current_step else "waiting"
    return "stopped" if order >= max(request.current_step, 1) else "done"


def _payload(request):
    data = request.payload or {}
    if request.request_type == ROLE_GRANT:
        return {
            "person": data.get("user_name"),
            "role": data.get("role_name"),
            "valid_from": data.get("valid_from"),
            "valid_to": data.get("valid_to"),
            "why_sensitive": data.get("reasons", []),
        }
    if request.request_type == TZS_LIMITS_CHANGE:
        return {
            "low_max": data.get("low_max"),
            "medium_max": data.get("medium_max"),
            "always_high": data.get("always_high", []),
        }
    if request.request_type == TWO_FACTOR_RESET:
        return {
            "person": data.get("user_name"),
            "identity_check": data.get("identity_check"),
            "approver_kind": "Designated Board representative"
            if data.get("target_is_ed")
            else "Executive Director",
        }
    if request.request_type in (CHILD_ADMISSION, CHILD_EXIT):
        # The admission number only; the child's name is never put in the approval record.
        return {
            "admission_number": data.get("admission_number"),
            "decision": data.get("target_status_label"),
            "effective_date": data.get("effective_date"),
            "approver_kind": "Executive Director",
        }
    if request.request_type == FINANCE_DELEGATION_CHANGE:
        return {
            "tier1_max": data.get("tier1_max"),
            "tier2_max": data.get("tier2_max"),
            "tier3_max": data.get("tier3_max"),
            "approver_kind": "Board Member",
        }
    if request.request_type == GRADE_SCALE_CHANGE:
        return {
            "scale": data.get("scale_name"),
            "version": data.get("version"),
            "grades": data.get("grades", []),
            "approver_kind": "Executive Director",
        }
    if request.request_type == PURCHASE_REQUISITION:
        return {
            "requisition": data.get("number"),
            "department": data.get("department"),
            "lines": data.get("line_count"),
            "estimated_total_tzs": data.get("estimated_total_tzs"),
            "needed_by": data.get("needed_by"),
        }
    if request.request_type in (PROJECT_START, PROJECT_CLOSURE):
        return {
            "project": data.get("number"),
            "title": data.get("title"),
            "budget_tzs": data.get("budget_tzs"),
            "outcome": data.get("outcome"),
            "note": data.get("note"),
        }
    if request.request_type in (ORDER_VARIANCE, QUOTATION_EXCEPTION):
        return {
            "requisition": data.get("number"),
            "estimate_tzs": data.get("estimated_total_tzs"),
            "requested_total_tzs": data.get("requested_total_tzs"),
            "basis": data.get("basis"),
            "justification": data.get("justification"),
        }
    if request.request_type == STOCK_ADJUSTMENT:
        return {
            "item": data.get("item_code"),
            "change": data.get("quantity"),
            "reason": data.get("reason"),
        }
    if request.request_type == EMPLOYMENT_TERMINATION:
        return {
            "employee": data.get("employee_name"),
            "employee_number": data.get("employee_number"),
            "reason": data.get("reason"),
            "last_day": data.get("end_date"),
        }
    if request.request_type == LEAVE_REQUEST:
        return {
            "employee": data.get("employee_name"),
            "employee_number": data.get("employee_number"),
            "leave_type": data.get("leave_type"),
            "from": data.get("start_date"),
            "to": data.get("end_date"),
            "working_days": data.get("days"),
        }
    if request.request_type == FINANCE_PAYMENT:
        return {
            "out_of_budget": data.get("out_of_budget"),
            "budget_note": data.get("budget_note"),
            "what": data.get("what"),
            "from_account": data.get("account_name"),
            "to_account": data.get("to_account_name"),
            "category": data.get("category_name"),
            "payee": data.get("payee"),
            "reference": data.get("reference"),
            "entry_date": data.get("entry_date"),
            "reverses": data.get("reverses_number"),
        }
    if request.request_type == BOARD_REP_DESIGNATION:
        return {
            "action": data.get("action"),
            "person": data.get("user_name"),
            "kind": data.get("kind"),
            "effective_from": data.get("effective_from"),
            "effective_to": data.get("effective_to"),
        }
    kind = data.get("kind", "")
    return {"kind": kind, "kind_label": limits.ALWAYS_HIGH_KINDS.get(kind, "")}


def _abilities(request, viewer, assignee_ids):
    from apps.rbac.permissions import can

    mine = request.requester_id == viewer.pk
    open_ = request.status in OPEN_STATUSES
    decides = (
        open_ and not mine and viewer.pk in assignee_ids and can(viewer, "approvals", "APPROVE")
    )
    return {
        "edit": mine and request.status == "DRAFT" and request.request_type == "GENERAL",
        "submit": mine and request.status == "DRAFT" and request.request_type == "GENERAL",
        "cancel": mine and (request.status == "DRAFT" or open_),
        "review": decides and request.status == "SUBMITTED",
        "approve": decides,
        "reject": decides and can(viewer, "approvals", "REJECT"),
        "comment": (mine or viewer.pk in assignee_ids) and request.status != "DRAFT",
    }


def request_summary(request, viewer) -> dict:
    assignees = [a for a in request.assignees.all() if a.step == request.current_step]
    ids = {a.user_id for a in assignees}
    return {
        "id": str(request.pk),
        "request_number": request.request_number,
        "request_type": request.request_type,
        "type_label": TYPE_LABELS.get(request.request_type, request.request_type),
        "title": request.title,
        "status": request.status,
        "risk_level": request.risk_level,
        "amount_tzs": request.amount_tzs,
        "requester": _person(request.requester),
        "department": (
            {"id": str(request.department_id), "name": request.department.name}
            if request.department_id
            else None
        ),
        "current_step": request.current_step,
        "waiting_for": [_person(a.user) for a in assignees],
        "submitted_at": request.submitted_at,
        "decided_at": request.decided_at,
        "created_at": request.created_at,
        "can": _abilities(request, viewer, ids),
    }


def request_detail(request, viewer) -> dict:
    from apps.core import documents

    data = request_summary(request, viewer)
    data.update(
        can_attach_files=documents.PARENTS["approvals.ApprovalRequest"].can_attach(
            viewer, request.pk
        ),
        attachments=[
            documents.payload(d, viewer)
            for d in documents.list_for(viewer, "approvals.ApprovalRequest", request.pk)
        ],
        description=request.description,
        decision_comment=request.decision_comment,
        payload=_payload(request),
        version=request.version,
        local_reference=request.local_reference,
        created_offline=request.created_offline,
        needs_password=request.risk_level == "HIGH",
        route=[
            {
                "order": entry["order"],
                "label": entry["label"],
                "source": entry.get("source", ""),
                "escalated_to": entry.get("escalated_to"),
                "state": _route_state(request, entry),
            }
            for entry in request.route
        ],
        history=[
            {
                "id": action.pk,
                "action": action.action,
                "actor": _person(action.actor),
                "from_status": action.from_status,
                "to_status": action.to_status,
                "step": action.step,
                "comment": action.comment,
                "at": action.created_at,
            }
            for action in request.actions.select_related("actor")
        ],
    )
    return data


def policy_payload(policy) -> dict:
    return {
        "id": str(policy.pk),
        "version_number": policy.version_number,
        "state": policy.state,
        "state_label": policy.get_state_display(),
        "low_max": policy.low_max,
        "medium_max": policy.medium_max,
        "always_high": policy.always_high,
        "reason": policy.reason,
        "is_ratified": policy.is_ratified,
        "ratified_by": _person(policy.ratified_by),
        "ratified_at": policy.ratified_at,
        "ratified_authority": policy.ratified_authority,
        "request_id": str(policy.request_id) if policy.request_id else None,
        "created_at": policy.created_at,
    }


def delegation_payload(policy) -> dict:
    return {
        "id": str(policy.pk),
        "version_number": policy.version_number,
        "state": policy.state,
        "state_label": policy.get_state_display(),
        "tier1_max": policy.tier1_max,
        "tier2_max": policy.tier2_max,
        "tier3_max": policy.tier3_max,
        "reason": policy.reason,
        "ratified_by": _person(policy.ratified_by),
        "ratified_at": policy.ratified_at,
        "ratified_authority": policy.ratified_authority,
        "request_id": str(policy.request_id) if policy.request_id else None,
        "created_at": policy.created_at,
    }
