from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import serializers as s
from . import services
from .models import Item, StockMovement


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "stores"
    rbac_actions = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class ItemListView(_View):
    def get(self, request):
        qs = services.items_queryset(request.query_params)
        if request.query_params.get("low") == "1":
            qs = [i for i in qs if i.reorder_level > 0 and i.stock <= i.reorder_level]
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([s.item(i) for i in page])

    def post(self, request):
        data = s.ItemInput(data=request.data)
        data.is_valid(raise_exception=True)
        i = services.add_item(request.user, data.validated_data)
        return Response(s.item(i, 0), status=status.HTTP_201_CREATED)


class ItemDetailView(_View):
    def get(self, request, pk):
        i = get_object_or_404(Item, pk=pk)
        return Response(s.item(i, services.on_hand(i)))

    def patch(self, request, pk):
        get_object_or_404(Item, pk=pk)
        data = s.ItemChangeInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        i = services.change_item(request.user, pk, data.validated_data)
        return Response(s.item(i, services.on_hand(i)))


class MovementListView(_View):
    def get(self, request):
        qs = StockMovement.objects.select_related(
            "item", "department", "recorded_by", "approved_by"
        )
        if request.query_params.get("item"):
            qs = qs.filter(item_id=request.query_params["item"])
        if request.query_params.get("kind"):
            qs = qs.filter(kind=request.query_params["kind"])
        paginator = StandardPagination()
        page = paginator.paginate_queryset(qs, request)
        return paginator.get_paginated_response([s.movement(m) for m in page])


class IssueView(_View):
    def post(self, request):
        data = s.IssueInput(data=request.data)
        data.is_valid(raise_exception=True)
        m = services.issue(request.user, data.validated_data)
        return Response(s.movement(m), status=status.HTTP_201_CREATED)


class ReturnView(_View):
    def post(self, request):
        data = s.ReturnInput(data=request.data)
        data.is_valid(raise_exception=True)
        m = services.return_to_stores(request.user, data.validated_data)
        return Response(s.movement(m), status=status.HTTP_201_CREATED)


class AdjustmentView(_View):
    def post(self, request):
        data = s.AdjustmentInput(data=request.data)
        data.is_valid(raise_exception=True)
        r = services.request_adjustment(request.user, data.validated_data)
        return Response(
            {"request_id": str(r.pk), "request_number": r.request_number},
            status=status.HTTP_201_CREATED,
        )


class DepartmentChoicesView(_View):
    """Department names for the issue form (names only)."""

    def get(self, request):
        from apps.organisation.models import Department

        rows = Department.objects.filter(is_archived=False).order_by("name")
        return Response({"results": [{"id": str(d.pk), "name": d.name} for d in rows]})
