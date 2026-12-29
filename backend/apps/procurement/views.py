from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import serializers as s
from . import services
from .models import PurchaseOrder, Requisition, Supplier


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "procurement"
    rbac_actions = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class _ViewOnlyGate(_View):
    """The service decides who may write (it accepts more than one key); the gate is VIEW."""

    rbac_actions = {"get": "VIEW", "post": "VIEW", "patch": "VIEW"}


class SupplierListView(_View):
    def get(self, request):
        qs = Supplier.objects.all()
        if q := (request.query_params.get("q") or "").strip():
            qs = qs.filter(name__icontains=q)
        if request.query_params.get("active") == "1":
            qs = qs.filter(is_active=True)
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([s.supplier(x) for x in page])

    def post(self, request):
        data = s.SupplierInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            s.supplier(services.add_supplier(request.user, data.validated_data)),
            status=status.HTTP_201_CREATED,
        )


class SupplierDetailView(_View):
    def patch(self, request, pk):
        get_object_or_404(Supplier, pk=pk)
        data = s.SupplierChangeInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        return Response(s.supplier(services.change_supplier(request.user, pk, data.validated_data)))


class RequisitionListView(_ViewOnlyGate):
    def get(self, request):
        paginator = StandardPagination()
        page = paginator.paginate_queryset(
            services.requisitions_queryset(request.query_params), request
        )
        return paginator.get_paginated_response([s.requisition(r) for r in page])

    def post(self, request):
        data = s.RequisitionInput(data=request.data)
        data.is_valid(raise_exception=True)
        r = services.raise_requisition(request.user, data.validated_data)
        r = services.requisitions_queryset({}).get(pk=r.pk)
        return Response(s.requisition(r), status=status.HTTP_201_CREATED)


class QuotationView(_View):
    def post(self, request):
        data = s.QuotationInput(data=request.data)
        data.is_valid(raise_exception=True)
        q = services.record_quotation(request.user, data.validated_data)
        return Response(s.quotation(q) | {"id": str(q.pk)}, status=status.HTTP_201_CREATED)


class VarianceView(_View):
    def post(self, request):
        data = s.VarianceInput(data=request.data)
        data.is_valid(raise_exception=True)
        r = services.request_variance(request.user, data.validated_data)
        return Response({"request_id": str(r.pk)}, status=status.HTTP_201_CREATED)


class ExceptionView(_View):
    def post(self, request):
        data = s.ExceptionInput(data=request.data)
        data.is_valid(raise_exception=True)
        r = services.request_quotation_exception(request.user, data.validated_data)
        return Response({"request_id": str(r.pk)}, status=status.HTTP_201_CREATED)


class PolicyView(_View):
    def get(self, request):
        from . import policy

        return Response(policy.as_dict())


class OrderListView(_View):
    def get(self, request):
        paginator = StandardPagination()
        page = paginator.paginate_queryset(services.orders_queryset(request.query_params), request)
        return paginator.get_paginated_response([s.order(o) for o in page])

    def post(self, request):
        data = s.OrderInput(data=request.data)
        data.is_valid(raise_exception=True)
        o = services.issue_order(request.user, data.validated_data)
        return Response(
            s.order(services.orders_queryset({}).get(pk=o.pk)), status=status.HTTP_201_CREATED
        )


class OrderDetailView(_View):
    def get(self, request, pk):
        get_object_or_404(PurchaseOrder, pk=pk)
        return Response(s.order(services.orders_queryset({}).get(pk=pk)))


class OrderCancelView(_View):
    rbac_actions = {"post": "EDIT"}

    def post(self, request, pk):
        get_object_or_404(PurchaseOrder, pk=pk)
        o = services.cancel_order(request.user, pk)
        return Response(s.order(services.orders_queryset({}).get(pk=o.pk)))


class ReceiveView(_ViewOnlyGate):
    def post(self, request):
        data = s.ReceiptInput(data=request.data)
        data.is_valid(raise_exception=True)
        g = services.receive_goods(request.user, data.validated_data)
        return Response(
            s.order(services.orders_queryset({}).get(pk=g.order_id)) | {"receipt_number": g.number},
            status=status.HTTP_201_CREATED,
        )


_ = Requisition


class DepartmentChoicesView(_View):
    def get(self, request):
        from apps.organisation.models import Department

        rows = Department.objects.filter(is_archived=False).order_by("name")
        return Response({"results": [{"id": str(d.pk), "name": d.name} for d in rows]})
