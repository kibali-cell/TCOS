from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from rest_framework import status
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.rbac.models import UserRole
from apps.rbac.permissions import effective_permissions, permissions_payload

from . import reauth, recovery, services, twofactor
from .models import UserSession
from .permissions import IsSignedIn
from .serializers import (
    CodeSerializer,
    ForgotPasswordSerializer,
    LoginSerializer,
    PasswordChangeSerializer,
    ReauthSerializer,
    ResetPasswordSerializer,
    TwoFactorLoginSerializer,
    UserProfileSerializer,
    UserSessionSerializer,
)


def _session_info(request) -> dict:
    session = request.session
    login_at = session.get("login_at")
    absolute = (
        datetime.fromtimestamp(login_at, tz=UTC)
        + timedelta(seconds=settings.TCOS_SESSION_ABSOLUTE_SECONDS)
        if login_at
        else None
    )
    return {
        "idle_expires_at": session.get_expiry_date(),
        "absolute_expires_at": absolute,
    }


def _roles_payload(user) -> list[dict]:
    rows = (
        UserRole.objects.filter(user=user, revoked_at__isnull=True, role__is_active=True)
        .select_related("role", "department")
        .order_by("role__name")
    )
    return [
        {
            "code": r.role.code,
            "name": r.role.name,
            "department": r.department.name if r.department_id else None,
        }
        for r in rows
    ]


def device_payload(request) -> dict:
    """Offline mode is allowed only on a registered, active device that proved its key for
    this session. Any other browser can sign in online but is never offline-enabled."""
    row = (
        UserSession.objects.filter(session_key=request.session.session_key, ended_at__isnull=True)
        .select_related("device")
        .first()
    )
    device = row.device if row else None
    usable = bool(
        device and device.status == "ACTIVE" and device.assigned_user_id == request.user.pk
    )
    return {
        "registered": usable,
        "device_id": str(device.pk) if usable else None,
        "offline_allowed": usable,
        "lock_after_seconds": settings.TCOS_INACTIVITY_LOCK_SECONDS,
    }


def _auth_payload(request) -> dict:
    user = request.user
    return {
        "user": UserProfileSerializer(user).data,
        "session": _session_info(request),
        # The frontend uses these to decide what to show. The server still checks every call.
        "permissions": permissions_payload(effective_permissions(user)),
        "roles": _roles_payload(user),
        "two_factor": twofactor.status_payload(user),
        "device": device_payload(request),
    }


# The login view has no session yet, so DRF would skip CSRF checking. It is
# enforced explicitly to prevent "login CSRF".
@method_decorator(csrf_protect, name="dispatch")
class LoginView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]  # explicit: signing in is public by definition

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.sign_in(
            request,
            serializer.validated_data["username"],
            serializer.validated_data["password"],
        )
        if user is None:
            # Password right, second step still needed. Nothing about the account is revealed.
            return Response({"two_factor_required": True})
        return Response(_auth_payload(request))


@method_decorator(csrf_protect, name="dispatch")
class LoginTwoFactorView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]  # the pending state in the session is the credential

    def post(self, request):
        data = TwoFactorLoginSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        services.complete_two_factor(
            request, data.validated_data["code"], recovery=data.validated_data["recovery"]
        )
        return Response(_auth_payload(request))


@method_decorator(csrf_protect, name="dispatch")
class ForgotPasswordView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]  # public by definition; answers identically for any input

    def post(self, request):
        data = ForgotPasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        recovery.request_reset(request, data.validated_data["identifier"])
        return Response(
            {"detail": recovery.GENERIC_REQUEST_MESSAGE}, status=status.HTTP_202_ACCEPTED
        )


@method_decorator(csrf_protect, name="dispatch")
class ResetPasswordView(APIView):
    authentication_classes: list = []
    permission_classes = [AllowAny]  # the single-use token is the credential

    def post(self, request):
        data = ResetPasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        recovery.confirm_reset(
            request, data.validated_data["token"], data.validated_data["new_password"]
        )
        return Response({"detail": "Your password has been changed. You can sign in now."})


class _TwoFactorView(APIView):
    permission_classes = [IsSignedIn]
    allow_password_change_pending = True  # reachable while two-factor set-up is required


class TwoFactorStatusView(_TwoFactorView):
    def get(self, request):
        return Response(twofactor.status_payload(request.user))


class TwoFactorEnrolView(_TwoFactorView):
    def post(self, request):
        return Response(twofactor.begin_enrolment(request.user))


class TwoFactorConfirmView(_TwoFactorView):
    def post(self, request):
        data = CodeSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        codes = twofactor.confirm_enrolment(request.user, data.validated_data["code"])
        return Response({"recovery_codes": codes})  # shown once


class TwoFactorDisableView(_TwoFactorView):
    def post(self, request):
        data = ReauthSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        twofactor.disable(request.user, **data.validated_data)
        return Response(twofactor.status_payload(request.user))


class TwoFactorRecoveryCodesView(_TwoFactorView):
    def post(self, request):
        data = ReauthSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        codes = twofactor.renew_recovery_codes(request.user, **data.validated_data)
        return Response({"recovery_codes": codes})


class LogoutView(APIView):
    permission_classes = [IsSignedIn]
    allow_password_change_pending = True

    def post(self, request):
        # Decide before the session ends: only a registered device may keep local data.
        keep = device_payload(request)["registered"]
        services.end_current_session(request, UserSession.EndReason.LOGOUT)
        # Unregistered devices clear local data by default. Registered ones keep the encrypted
        # store but must still drop any unlocked key material (the client does this).
        return Response({"clear_local_data": not keep, "clear_key_material": True})


class MeView(APIView):
    permission_classes = [IsSignedIn]
    allow_password_change_pending = True

    def get(self, request):
        return Response(_auth_payload(request))


class SessionListView(APIView):
    permission_classes = [IsSignedIn]
    allow_password_change_pending = True

    def get(self, request):
        sessions = services.list_active_sessions(request.user)
        serializer = UserSessionSerializer(
            sessions, many=True, context={"current_session_key": request.session.session_key}
        )
        return Response({"results": serializer.data})


class SessionDetailView(APIView):
    """End one of the signed-in user's other sessions."""

    permission_classes = [IsSignedIn]
    allow_password_change_pending = True

    def delete(self, request, pk):
        user_session = UserSession.objects.filter(
            pk=pk, user=request.user, ended_at__isnull=True
        ).first()
        if user_session is None:
            raise NotFound()
        if user_session.session_key == request.session.session_key:
            raise ValidationError(
                {"detail": ["This is the session you are using. Use sign out instead."]}
            )
        services.sign_out_device(request.user, user_session)
        return Response(status=status.HTTP_204_NO_CONTENT)


class EndOtherSessionsView(APIView):
    """'Sign out other devices': ends every session except the current one."""

    permission_classes = [IsSignedIn]
    allow_password_change_pending = True

    def post(self, request):
        ended = services.end_other_sessions(
            request.user, request.session.session_key, UserSession.EndReason.SIGNED_OUT_BY_USER
        )
        return Response({"ended": ended})


class ReauthView(APIView):
    """Confirm it is the same person before a high-risk decision (valid for a few minutes)."""

    permission_classes = [IsSignedIn]

    def post(self, request):
        password = str(request.data.get("password") or "")
        code = str(request.data.get("code") or "")
        return Response(reauth.confirm(request.user, request.session, password, code))


class PasswordChangeView(APIView):
    permission_classes = [IsSignedIn]
    allow_password_change_pending = True

    def post(self, request):
        serializer = PasswordChangeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        ended = services.change_password(
            request,
            request.user,
            serializer.validated_data["current_password"],
            serializer.validated_data["new_password"],
        )
        return Response({"ended_other_sessions": ended})
