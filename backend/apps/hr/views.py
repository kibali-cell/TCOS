"""HR API. The basic directory needs `hr` VIEW; the personal tier needs `hr` EDIT."""

from datetime import date

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission, can

from . import serializers as s
from . import services
from .models import Employee, LeaveRequest, LeaveType


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "hr"
    rbac_actions = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class _Edit(_View):
    rbac_actions = {"get": "EDIT", "post": "EDIT", "patch": "EDIT"}


class EmployeeListView(_View):
    def get(self, request):
        paginator = StandardPagination()
        page = paginator.paginate_queryset(
            services.employees_queryset(request.query_params), request
        )
        return paginator.get_paginated_response([s.employee(e) for e in page])

    def post(self, request):
        data = s.EmployeeInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            s.employee(services.add_employee(request.user, data.validated_data), detail=True),
            status=status.HTTP_201_CREATED,
        )


class EmployeeDetailView(_View):
    def get(self, request, pk):
        e = get_object_or_404(Employee.objects.select_related("department", "position"), pk=pk)
        try:
            on = date.fromisoformat(request.query_params.get("on") or "")
        except ValueError:
            on = timezone.localdate()
        body = s.employee(e, detail=True)
        body["balances"] = services.balances(e, on)
        pending = services.open_termination(e)
        body["termination_request_id"] = str(pending.pk) if pending else None
        body["can_see_personal"] = can(request.user, "hr", "EDIT")
        return Response(body)

    def patch(self, request, pk):
        get_object_or_404(Employee, pk=pk)
        data = s.EmployeeChangeInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        e = services.change_employee(request.user, pk, data.validated_data)
        return Response(s.employee(e, detail=True))


class EndView(_Edit):
    def post(self, request, pk):
        get_object_or_404(Employee, pk=pk)
        data = s.EndInput(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        e, pending = services.end_employment(
            request.user, pk, v["end_date"], v["reason"], v.get("procedure_note", "")
        )
        if pending is not None:  # waits for the Executive Director (D-157)
            return Response(
                {"request_id": str(pending.pk), "request_number": pending.request_number},
                status=status.HTTP_202_ACCEPTED,
            )
        return Response(s.employee(e, detail=True))


class SensitiveView(_Edit):
    def get(self, request, pk):
        get_object_or_404(Employee, pk=pk)
        return Response(s.sensitive(services.sensitive_of(request.user, pk)))

    def patch(self, request, pk):
        get_object_or_404(Employee, pk=pk)
        data = s.SensitiveInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(
            s.sensitive(services.change_sensitive(request.user, pk, data.validated_data))
        )


class LeaveTypeListView(_View):
    rbac_actions = {"get": "VIEW", "post": "EDIT"}

    def get(self, request):
        return Response({"results": [s.leave_type(t) for t in LeaveType.objects.all()]})

    def post(self, request):
        data = s.LeaveTypeInput(data=request.data)
        data.is_valid(raise_exception=True)
        t = services.save_leave_type(request.user, data.validated_data)
        return Response(s.leave_type(t), status=status.HTTP_201_CREATED)


class LeaveTypeDetailView(_View):
    rbac_actions = {"patch": "EDIT"}

    def patch(self, request, pk):
        get_object_or_404(LeaveType, pk=pk)
        data = s.LeaveTypeInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            s.leave_type(services.save_leave_type(request.user, data.validated_data, pk))
        )


class LeaveListView(_View):
    def get(self, request):
        qs = LeaveRequest.objects.select_related("employee", "leave_type")
        if request.query_params.get("employee"):
            qs = qs.filter(employee_id=request.query_params["employee"])
        if request.query_params.get("status"):
            qs = qs.filter(status=request.query_params["status"])
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([s.leave(r) for r in page])

    def post(self, request):
        data = s.LeaveInput(data=request.data)
        data.is_valid(raise_exception=True)
        row = services.request_leave(request.user, data.validated_data)
        return Response(s.leave(row), status=status.HTTP_201_CREATED)


class DepartmentChoicesView(_View):
    """Departments and their posts, for the employee form. Names only: HR needs no access to
    the organisation settings (D-121)."""

    def get(self, request):
        from apps.organisation.models import Department

        rows = Department.objects.filter(is_archived=False).prefetch_related("positions")
        return Response(
            {
                "results": [
                    {
                        "id": str(d.pk),
                        "name": d.name,
                        "positions": [
                            {"id": str(p.pk), "title": p.title}
                            for p in d.positions.all()
                            if not p.is_archived
                        ],
                    }
                    for d in rows
                ]
            }
        )
