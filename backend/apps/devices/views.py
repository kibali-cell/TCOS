"""Device API.

* Administration (module ``devices``): list, register, rename, code, revoke, reactivate, lease.
* Own devices (signed in): list, enrol, suspend, link the session.
* Proof-only (no session): challenge, check-in, quarantine upload. The device's signature over a
  fresh server challenge is the credential; every refusal is audited.
* Review (module ``sync_review``): list and decide quarantined changes.
"""

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import User
from apps.accounts.permissions import IsSignedIn
from apps.audit.models import AuditEvent
from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import serializers as s
from . import services
from .models import Device, QuarantinedChange


def _drop_dead_session(request) -> None:
    """If this very request's session was just ended (own device suspended or revoked), clear
    the cookie instead of letting Django fail trying to save a deleted session."""
    from django.contrib.sessions.models import Session

    key = request.session.session_key
    if key and not Session.objects.filter(session_key=key).exists():
        request.session.flush()


ADMIN_ACTIONS = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class _DeviceAdminView(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "devices"
    rbac_actions = ADMIN_ACTIONS


class DeviceListView(_DeviceAdminView):
    def get(self, request):
        p = request.query_params
        queryset = services.device_queryset(
            p.get("search", "").strip(), p.get("status", "").upper(), p.get("user", "")
        )
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request, view=None)
        return paginator.get_paginated_response([s.device_out(d) for d in page])

    def post(self, request):
        data = s.RegisterSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        assigned = None
        if data.validated_data["assigned_user"]:
            assigned = get_object_or_404(User, pk=data.validated_data["assigned_user"])
        device, code = services.register_device(
            request.user,
            name=data.validated_data["name"],
            device_type=data.validated_data["device_type"],
            assigned_user=assigned,
        )
        # The code is shown this once; only its hash is stored.
        return Response(
            {"device": s.device_out(device), "enrolment_code": code},
            status=status.HTTP_201_CREATED,
        )


class DeviceDetailView(_DeviceAdminView):
    def get(self, request, pk):
        device = get_object_or_404(services.device_queryset(), pk=pk)
        return Response(s.device_out(device))

    def patch(self, request, pk):
        data = s.RenameSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device = get_object_or_404(Device, pk=pk)
        services.update_device(request.user, device, name=data.validated_data["name"])
        return Response(s.device_out(get_object_or_404(services.device_queryset(), pk=pk)))


class DeviceCodeView(_DeviceAdminView):
    def post(self, request, pk):
        device = get_object_or_404(Device, pk=pk)
        code = services.new_enrolment_code(request.user, device)
        return Response({"enrolment_code": code}, status=status.HTTP_201_CREATED)


class DeviceRevokeView(_DeviceAdminView):
    rbac_actions = {"post": "EDIT"}

    def post(self, request, pk):
        data = s.ReasonSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device = get_object_or_404(Device, pk=pk)
        services.revoke_device(request.user, device, data.validated_data["reason"])
        _drop_dead_session(request)
        return Response(s.device_out(get_object_or_404(services.device_queryset(), pk=pk)))


class DeviceReactivateView(_DeviceAdminView):
    rbac_actions = {"post": "APPROVE"}  # Administrator only by default (D-085 #1)

    def post(self, request, pk):
        data = s.IdentityCheckSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device = get_object_or_404(Device, pk=pk)
        services.reactivate_device(request.user, device, data.validated_data["identity_check"])
        return Response(s.device_out(get_object_or_404(services.device_queryset(), pk=pk)))


class DeviceLeaseView(_DeviceAdminView):
    rbac_actions = {"post": "EDIT"}

    def post(self, request, pk):
        data = s.LeaseSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device = get_object_or_404(Device, pk=pk)
        services.extend_lease(request.user, device, data.validated_data["days"])
        return Response(s.device_out(get_object_or_404(services.device_queryset(), pk=pk)))


class DeviceHistoryView(_DeviceAdminView):
    def get(self, request, pk):
        device = get_object_or_404(Device, pk=pk)
        events = AuditEvent.objects.filter(
            object_type="devices.Device", object_id=str(device.pk)
        ).order_by("-id")[:200]
        return Response(
            {
                "results": [
                    {
                        "id": e.pk,
                        "occurred_at": e.occurred_at,
                        "event_type": e.event_type,
                        "actor": e.actor_username,
                        "success": e.success,
                        "metadata": e.metadata,
                    }
                    for e in events
                ]
            }
        )


# --- The signed-in user's own devices ------------------------------------------------------


class _SignedIn(APIView):
    permission_classes = [IsSignedIn]


class MyDevicesView(_SignedIn):
    def get(self, request):
        rows = Device.objects.filter(assigned_user=request.user).order_by("-registered_at")
        return Response({"results": [s.own_device_out(d) for d in rows]})


class EnrolView(_SignedIn):
    def post(self, request):
        data = s.EnrolSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device = services.enrol_device(
            request.user,
            code=data.validated_data["code"],
            public_key=data.validated_data["public_key"],
            signature=data.validated_data["signature"],
            session_key=request.session.session_key,
        )
        return Response(
            {"device": s.own_device_out(device), "state": services.device_state(device)},
            status=status.HTTP_201_CREATED,
        )


class SuspendOwnView(_SignedIn):
    def post(self, request, pk):
        device = services.suspend_own_device(request.user, pk)
        _drop_dead_session(request)
        return Response(s.own_device_out(device))


class LinkSessionView(_SignedIn):
    """Prove this browser holds a registered device's key and tie the session to it."""

    def post(self, request):
        data = s.ProofSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        device = services.authenticate_device(v["device_id"], v["challenge_id"], v["signature"])
        services.link_session(request.user, device, request.session.session_key)
        return Response(services.device_state(device))


# --- Proof-only endpoints (no session) -----------------------------------------------------


class _ProofView(APIView):
    authentication_classes: list = []
    permission_classes = [
        AllowAny
    ]  # public by definition; the device's signature is the credential


class ChallengeView(_ProofView):
    def post(self, request):
        data = s.ChallengeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        challenge = services.issue_challenge(data.validated_data["device_id"])
        return Response({"challenge_id": str(challenge.pk), "nonce": challenge.nonce})


class CheckInView(_ProofView):
    def post(self, request):
        data = s.ProofSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        device = services.authenticate_device(v["device_id"], v["challenge_id"], v["signature"])
        return Response(services.check_in(device, wiped=v["wiped"]))


class QuarantineSendView(_ProofView):
    def post(self, request):
        data = s.QuarantineSendSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        device = services.authenticate_device(v["device_id"], v["challenge_id"], v["signature"])
        return Response(services.quarantine_changes(device, v["changes"]))


# --- Review of held changes ----------------------------------------------------------------


class _ReviewView(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "sync_review"
    rbac_actions = {"get": "VIEW", "post": "APPROVE"}


class QuarantineListView(_ReviewView):
    def get(self, request):
        queryset = QuarantinedChange.objects.select_related("device", "reviewed_by")
        wanted = request.query_params.get("status", "PENDING").upper()
        if wanted != "ALL":
            queryset = queryset.filter(review_status=wanted)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset.order_by("-received_at"), request, view=None)
        return paginator.get_paginated_response([s.quarantine_out(r) for r in page])


class QuarantineDecideView(_ReviewView):
    def post(self, request, pk):
        data = s.DecisionSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        row = get_object_or_404(QuarantinedChange, pk=pk)
        services.decide_quarantined(
            request.user, row, data.validated_data["decision"], data.validated_data["note"]
        )
        row = QuarantinedChange.objects.select_related("device", "reviewed_by").get(pk=pk)
        return Response(s.quarantine_out(row))
