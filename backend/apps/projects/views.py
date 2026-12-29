from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import serializers as s
from . import services
from .models import Project


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "projects"
    rbac_actions = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class _Edit(_View):
    rbac_actions = {"post": "EDIT"}


class ProjectListView(_View):
    def get(self, request):
        paginator = StandardPagination()
        page = paginator.paginate_queryset(
            services.projects_queryset(request.query_params), request
        )
        return paginator.get_paginated_response([s.project(p) for p in page])

    def post(self, request):
        data = s.ProjectInput(data=request.data)
        data.is_valid(raise_exception=True)
        p = services.add_project(request.user, data.validated_data)
        return Response(s.project(p, full=True), status=status.HTTP_201_CREATED)


class ProjectDetailView(_View):
    def get(self, request, pk):
        return Response(s.project(get_object_or_404(Project, pk=pk), full=True))

    def patch(self, request, pk):
        get_object_or_404(Project, pk=pk)
        data = s.ProjectChangeInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        p = services.change_project(request.user, pk, data.validated_data)
        return Response(s.project(p, full=True))


class StartView(_Edit):
    def post(self, request, pk):
        get_object_or_404(Project, pk=pk)
        r = services.request_start(request.user, pk)
        return Response({"request_id": str(r.pk)}, status=status.HTTP_201_CREATED)


class CloseView(_Edit):
    def post(self, request, pk):
        get_object_or_404(Project, pk=pk)
        data = s.ClosureInput(data=request.data)
        data.is_valid(raise_exception=True)
        r = services.request_closure(request.user, pk, **data.validated_data)
        return Response({"request_id": str(r.pk)}, status=status.HTTP_201_CREATED)


class CancelView(_Edit):
    def post(self, request, pk):
        get_object_or_404(Project, pk=pk)
        data = s.ReasonInput(data=request.data)
        data.is_valid(raise_exception=True)
        p = services.cancel_planned(request.user, pk, data.validated_data["reason"])
        return Response(s.project(p, full=True))


class HoldView(_Edit):
    hold = True

    def post(self, request, pk):
        get_object_or_404(Project, pk=pk)
        data = s.ReasonInput(data=request.data)
        data.is_valid(raise_exception=True)
        p = services.set_hold(request.user, pk, self.hold, data.validated_data["reason"])
        return Response(s.project(p, full=True))


class ResumeView(HoldView):
    hold = False


class MilestoneView(_Edit):
    def post(self, request):
        data = s.MilestoneInput(data=request.data)
        data.is_valid(raise_exception=True)
        m = services.add_milestone(request.user, data.validated_data)
        return Response(s.milestone(m), status=status.HTTP_201_CREATED)


class MilestoneActionView(_Edit):
    def post(self, request, pk):
        data = s.MilestoneActionInput(data=request.data)
        data.is_valid(raise_exception=True)
        m = services.update_milestone(
            request.user, pk, data.validated_data["action"], data.validated_data.get("note")
        )
        return Response(s.milestone(m))


class NoteView(_Edit):
    def post(self, request):
        data = s.NoteInput(data=request.data)
        data.is_valid(raise_exception=True)
        n = services.add_note(request.user, data.validated_data)
        return Response(s.note(n), status=status.HTTP_201_CREATED)


class SummaryView(_View):
    def get(self, request):
        return Response(services.summary())
