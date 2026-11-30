"""Synchronisation API. A device is the registered, active device the signed-in session was
proven to belong to (Slice 8); nobody can sync from a browser that is not one."""

from __future__ import annotations

from django.conf import settings
from rest_framework import status
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import UserSession
from apps.accounts.permissions import IsSignedIn
from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import conflicts, history, pull, push
from .models import Conflict, Event, Mutation


class DeviceRequired(APIException):
    status_code = 400
    default_code = "device_required"
    default_detail = "Register this device and sign in on it before synchronising."


class TooLarge(APIException):
    status_code = 413
    default_code = "payload_too_large"
    default_detail = "That is too much to send at once. Send fewer changes."


def session_device(request):
    row = (
        UserSession.objects.filter(session_key=request.session.session_key, ended_at__isnull=True)
        .select_related("device")
        .first()
    )
    return row.device if row else None


def require_device(request):
    device = session_device(request)
    if device is None:
        raise DeviceRequired()
    if device.assigned_user_id != request.user.pk:
        raise PermissionDenied("This device belongs to someone else.", "device_not_yours")
    history.check_rate(device.pk)
    return device


def _check_size(request):
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length > settings.TCOS_SYNC_MAX_BODY_BYTES:
        raise TooLarge()


class _SignedIn(APIView):
    permission_classes = [IsSignedIn]


class PullView(_SignedIn):
    def post(self, request):
        _check_size(request)
        device = require_device(request)
        body = request.data if isinstance(request.data, dict) else {}
        answer = pull.pull(
            request.user,
            device,
            cursor=body.get("cursor"),
            limit=body.get("limit"),
            protocol_version=body.get("protocol_version"),
            app_version=body.get("app_version", ""),
        )
        if answer.get("blocked"):
            return Response(
                {
                    "error": {
                        "code": "device_blocked",
                        "message": "This device is not allowed to synchronise.",
                        "details": answer["device"],
                    }
                },
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(answer)


class PushView(_SignedIn):
    def post(self, request):
        _check_size(request)
        device = require_device(request)
        body = request.data if isinstance(request.data, dict) else {}
        return Response(push.push(request.user, device, body))


class ConflictListView(_SignedIn):
    def get(self, request):
        rows = Conflict.objects.filter(user=request.user).order_by("-created_at")
        wanted = request.query_params.get("status")
        rows = rows.filter(status=wanted.upper()) if wanted else rows.filter(status="OPEN")
        paginator = StandardPagination()
        page = paginator.paginate_queryset(rows, request, view=None)
        return paginator.get_paginated_response([conflicts.conflict_out(c) for c in page])


class ConflictResolveView(_SignedIn):
    def post(self, request, pk):
        body = request.data if isinstance(request.data, dict) else {}
        device = session_device(request)
        if device is not None and device.assigned_user_id != request.user.pk:
            device = None
        return Response(
            conflicts.resolve(
                request.user,
                device,
                pk,
                body.get("resolution"),
                body.get("mutation_id"),
                body.get("changes"),
            )
        )


def _mutation_out(m: Mutation) -> dict:
    return {
        "id": str(m.pk),
        "received_at": m.received_at,
        "device_id": str(m.device_id) if m.device_id else None,
        "user_id": str(m.user_id),
        "entity_type": m.entity_type,
        "entity_id": str(m.entity_id) if m.entity_id else None,
        "operation": m.operation,
        "status": m.status,
        "reason": m.reason_detail,
        "version": m.result_version,
    }


def _paged(request, rows, out):
    paginator = StandardPagination()
    page = paginator.paginate_queryset(rows, request, view=None)
    return paginator.get_paginated_response([out(r) for r in page])


def _filtered_events(request, rows):
    params = request.query_params
    if params.get("direction") in ("PULL", "PUSH"):
        rows = rows.filter(direction=params["direction"])
    if params.get("problems"):
        rows = rows.exclude(conflict_count=0, rejected_count=0, quarantined_count=0, error_code="")
    return rows


class MyHistoryView(_SignedIn):
    def get(self, request):
        rows = _filtered_events(request, Event.objects.filter(user_id=request.user.pk))
        return _paged(request, rows, history.event_out)


class MyMutationsView(_SignedIn):
    def get(self, request):
        rows = Mutation.objects.filter(user=request.user).order_by("-received_at")
        if request.query_params.get("status"):
            rows = rows.filter(status=request.query_params["status"].upper())
        return _paged(request, rows, _mutation_out)


class _AdminView(APIView):
    """Administrators' view of everyone's synchronisation. Needs sync_review.VIEW."""

    permission_classes = [RBACPermission]
    rbac_module = "sync_review"
    rbac_actions = {"get": "VIEW"}


class AllHistoryView(_AdminView):
    def get(self, request):
        rows = Event.objects.all()
        params = request.query_params
        if params.get("user"):
            rows = rows.filter(user_id=params["user"])
        if params.get("device"):
            rows = rows.filter(device_id=params["device"])
        return _paged(request, _filtered_events(request, rows), history.event_out)


class AllMutationsView(_AdminView):
    def get(self, request):
        rows = Mutation.objects.all().order_by("-received_at")
        params = request.query_params
        if params.get("user"):
            rows = rows.filter(user_id=params["user"])
        if params.get("device"):
            rows = rows.filter(device_id=params["device"])
        if params.get("status"):
            rows = rows.filter(status=params["status"].upper())
        return _paged(request, rows, _mutation_out)
