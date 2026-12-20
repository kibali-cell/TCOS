"""Child profiles and social welfare API. Out-of-tier records answer 404 (not 403) so their
existence is not revealed. Every read of a child's record is audited (D-127)."""

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import events
from apps.audit.service import record as audit
from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import access, services
from . import serializers as s
from .models import (
    CarePlan,
    Child,
    RestrictedAccess,
    SafeguardingConcern,
)

ACTIONS = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "children"
    rbac_actions = ACTIONS


class _WelfareView(_View):
    rbac_module = "social_welfare"


def _child(user, pk):
    return services.get_child(user, pk)


def _welfare_child(user, pk):
    child = _child(user, pk)
    if not access.can_see_welfare(user):
        raise NotFound()
    return child


class ChildListView(_View):
    def get(self, request):
        queryset = Child.objects.filter(is_archived=False)
        text = (request.query_params.get("q") or "").strip()
        if text:
            queryset = queryset.filter(
                Q(first_name__icontains=text)
                | Q(last_name__icontains=text)
                | Q(admission_number__icontains=text)
            )
        wanted = request.query_params.get("status")
        if wanted:
            queryset = queryset.filter(status=wanted)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(queryset, request)
        audit(
            events.CHILD_VIEWED,
            actor=request.user,
            object_type="children.Child",
            object_id="",
            metadata={"section": "list", "returned": len(page), "search": bool(text)},
        )
        return paginator.get_paginated_response([s.basic(c) for c in page])

    def post(self, request):
        data = s.ChildCreateInput(data=request.data)
        data.is_valid(raise_exception=True)
        child = services.create_child(request.user, data.validated_data)
        return Response(s.detail(child, request.user), status=status.HTTP_201_CREATED)


class ChildDetailView(_View):
    def get(self, request, pk):
        child = _child(request.user, pk)
        services.record_view(request.user, child)
        return Response(s.detail(child, request.user))

    def patch(self, request, pk):
        data = s.ChildInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        _child(request.user, pk)
        child = services.update_child(request.user, pk, data.validated_data)
        return Response(s.detail(child, request.user))


class SummaryView(_View):
    """Counts for the dashboard and the list header."""

    def get(self, request):
        counts = {c: 0 for c, _ in Child.Status.choices}
        for row in Child.objects.filter(is_archived=False).values_list("status", flat=True):
            counts[row] += 1
        return Response(counts)


class AdmissionView(_View):
    def post(self, request, pk):
        data = s.AdmissionInput(data=request.data)
        data.is_valid(raise_exception=True)
        _child(request.user, pk)
        req = services.request_admission(request.user, pk, **data.validated_data)
        return Response(
            {"request_id": str(req.pk), "request_number": req.request_number},
            status=status.HTTP_201_CREATED,
        )


class ExitView(_View):
    def post(self, request, pk):
        data = s.ExitInput(data=request.data)
        data.is_valid(raise_exception=True)
        _child(request.user, pk)
        req = services.request_exit(request.user, pk, **data.validated_data)
        return Response(
            {"request_id": str(req.pk), "request_number": req.request_number},
            status=status.HTTP_201_CREATED,
        )


class GuardianView(_WelfareView):
    def post(self, request, pk):
        data = s.GuardianInput(data=request.data)
        data.is_valid(raise_exception=True)
        _welfare_child(request.user, pk)
        guardian = services.add_guardian(request.user, pk, data.validated_data)
        return Response({"id": str(guardian.pk)}, status=status.HTTP_201_CREATED)


class PlacementView(_WelfareView):
    def post(self, request, pk):
        data = s.PlacementInput(data=request.data)
        data.is_valid(raise_exception=True)
        _welfare_child(request.user, pk)
        placement = services.add_placement(request.user, pk, data.validated_data)
        return Response({"id": str(placement.pk)}, status=status.HTTP_201_CREATED)


class NoteListView(_WelfareView):
    def get(self, request, pk):
        child = _welfare_child(request.user, pk)
        restricted = access.can_see_restricted(request.user, child)
        notes = child.notes.select_related("author")
        shown = notes if restricted else notes.filter(level="STANDARD")
        # The author may always read their own restricted note.
        if not restricted:
            own = notes.filter(level="RESTRICTED", author=request.user)
            shown = (shown | own).distinct().order_by("-created_at")
        rows = list(shown)
        services.record_view(request.user, child, "notes")
        if any(n.level == "RESTRICTED" for n in rows):
            audit(
                events.CHILD_RESTRICTED_VIEWED,
                actor=request.user,
                object_type="children.Child",
                object_id=child.pk,
                metadata={"admission_number": child.admission_number, "section": "notes"},
            )
        return Response({"results": [s.note(n) for n in rows]})

    def post(self, request, pk):
        data = s.NoteInput(data=request.data)
        data.is_valid(raise_exception=True)
        _welfare_child(request.user, pk)
        note = services.add_note(request.user, pk, data.validated_data)
        return Response(s.note(note), status=status.HTTP_201_CREATED)


class PlanListView(_WelfareView):
    def get(self, request, pk):
        child = _welfare_child(request.user, pk)
        plans = child.plans.select_related("created_by").prefetch_related("reviews__reviewer")
        services.record_view(request.user, child, "plans")
        return Response({"results": [s.plan(p) for p in plans]})

    def post(self, request, pk):
        data = s.PlanInput(data=request.data)
        data.is_valid(raise_exception=True)
        _welfare_child(request.user, pk)
        plan = services.add_plan(request.user, pk, data.validated_data)
        return Response(s.plan(plan), status=status.HTTP_201_CREATED)


class PlanReviewView(_WelfareView):
    def post(self, request, pk):
        data = s.ReviewInput(data=request.data)
        data.is_valid(raise_exception=True)
        plan = get_object_or_404(CarePlan.objects.select_related("child"), pk=pk)
        _welfare_child(request.user, plan.child_id)
        plan = services.review_plan(request.user, pk, data.validated_data)
        return Response(s.plan(plan))


class ConcernListView(_View):
    """Raising a concern needs ``safeguarding`` CREATE; reading needs lead or named access."""

    rbac_module = "safeguarding"
    # Anyone who may report may open this list; which concerns appear is decided per concern
    # (the reporter, the lead and people the lead named), so a reporter sees only their own.
    rbac_actions = {"get": "CREATE", "post": "CREATE"}

    def get(self, request, pk):
        child = _child(request.user, pk)
        rows = [
            c
            for c in child.concerns.select_related("reported_by").prefetch_related(
                "updates__author"
            )
            if access.can_see_concern(request.user, c)
        ]
        if not rows and not access.can_see_restricted(request.user, child):
            # Reporters with no access see nothing, and cannot tell if concerns exist.
            return Response({"results": []})
        if rows:
            audit(
                events.CHILD_RESTRICTED_VIEWED,
                actor=request.user,
                object_type="children.Child",
                object_id=child.pk,
                metadata={"admission_number": child.admission_number, "section": "concerns"},
            )
        return Response({"results": [s.concern(c) for c in rows]})

    def post(self, request, pk):
        data = s.ConcernInput(data=request.data)
        data.is_valid(raise_exception=True)
        _child(request.user, pk)
        concern = services.raise_concern(request.user, pk, data.validated_data)
        return Response({"id": str(concern.pk)}, status=status.HTTP_201_CREATED)


class ConcernUpdateView(_View):
    rbac_module = "safeguarding"
    rbac_actions = {"post": "EDIT"}

    def post(self, request, pk):
        data = s.ConcernUpdateInput(data=request.data)
        data.is_valid(raise_exception=True)
        if not SafeguardingConcern.objects.filter(pk=pk).exists():
            raise NotFound()
        concern = services.update_concern(request.user, pk, data.validated_data)
        return Response(s.concern(concern))


class RestrictedAccessView(_View):
    rbac_module = "safeguarding"
    rbac_actions = {"get": "VIEW", "post": "APPROVE"}

    def get(self, request, pk):
        child = _child(request.user, pk)
        rows = child.restricted_access.filter(revoked_at__isnull=True).select_related(
            "user", "granted_by"
        )
        return Response(
            {
                "results": [
                    {
                        "id": str(r.pk),
                        "user": str(r.user_id),
                        "user_name": r.user.full_name,
                        "reason": r.reason,
                        "granted_by": r.granted_by.full_name,
                        "granted_at": r.granted_at.isoformat(),
                    }
                    for r in rows
                ]
            }
        )

    def post(self, request, pk):
        data = s.AccessInput(data=request.data)
        data.is_valid(raise_exception=True)
        _child(request.user, pk)
        grant = services.grant_restricted_access(
            request.user, pk, data.validated_data["user"], data.validated_data["reason"]
        )
        return Response({"id": str(grant.pk)}, status=status.HTTP_201_CREATED)


class RestrictedAccessRevokeView(_View):
    rbac_module = "safeguarding"
    rbac_actions = {"post": "APPROVE"}

    def post(self, request, pk):
        if not RestrictedAccess.objects.filter(pk=pk, revoked_at__isnull=True).exists():
            raise NotFound()
        services.revoke_restricted_access(request.user, pk)
        return Response(status=status.HTTP_204_NO_CONTENT)
