"""Finance API. Every endpoint needs the `finance` permission; money going out only becomes a
ledger entry through an approved request."""

from datetime import date

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import serializers as s
from . import services
from .models import Account, Category, LedgerEntry


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "finance"
    rbac_actions = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class _Setup(_View):
    """Accounts and categories: reading needs VIEW, changing needs EDIT."""

    rbac_actions = {"get": "VIEW", "post": "EDIT", "patch": "EDIT"}


class AccountListView(_Setup):
    def get(self, request):
        return Response({"results": [s.account(a) for a in Account.objects.all()]})

    def post(self, request):
        data = s.AccountInput(data=request.data)
        data.is_valid(raise_exception=True)
        account = services.add_account(request.user, data.validated_data)
        return Response(s.account(account), status=status.HTTP_201_CREATED)


class AccountDetailView(_Setup):
    def patch(self, request, pk):
        data = s.AccountActiveInput(data=request.data)
        data.is_valid(raise_exception=True)
        account = services.set_account_active(request.user, pk, data.validated_data["is_active"])
        return Response(s.account(account))


class CategoryListView(_Setup):
    def get(self, request):
        return Response(
            {"results": [s.category(c) for c in Category.objects.filter(is_active=True)]}
        )

    def post(self, request):
        data = s.CategoryInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            s.category(services.add_category(request.user, data.validated_data)),
            status=status.HTTP_201_CREATED,
        )


class EntryListView(_View):
    def get(self, request):
        paginator = StandardPagination()
        page = paginator.paginate_queryset(services.entries_queryset(request.query_params), request)
        return paginator.get_paginated_response([s.entry(e) for e in page])


class EntryDetailView(_View):
    def get(self, request, pk):
        entry = get_object_or_404(
            LedgerEntry.objects.select_related("account", "to_account", "category", "reverses"),
            pk=pk,
        )
        return Response(s.entry(entry, request.user))


class IncomeView(_View):
    def post(self, request):
        data = s.IncomeInput(data=request.data)
        data.is_valid(raise_exception=True)
        req = services.request_income(request.user, data.validated_data)
        return Response(
            {"request_id": str(req.pk), "request_number": req.request_number},
            status=status.HTTP_201_CREATED,
        )


class PaymentView(_View):
    def post(self, request):
        data = s.PaymentInput(data=request.data)
        data.is_valid(raise_exception=True)
        req = services.request_payment(request.user, data.validated_data)
        return Response(
            {"request_id": str(req.pk), "request_number": req.request_number},
            status=status.HTTP_201_CREATED,
        )


class PayableOrdersView(_View):
    """Purchase orders a payment may be raised against (D-169). Money figures only."""

    def get(self, request):
        return Response({"results": services.payable_orders()})


class ReverseView(_View):
    def post(self, request, pk):
        data = s.ReverseInput(data=request.data)
        data.is_valid(raise_exception=True)
        req = services.request_reversal(request.user, pk, data.validated_data["reason"])
        return Response(
            {"request_id": str(req.pk), "request_number": req.request_number},
            status=status.HTTP_201_CREATED,
        )


class PendingView(_View):
    def get(self, request):
        return Response({"results": [s.pending(r) for r in services.pending_requests()]})


class SummaryView(_View):
    def get(self, request):
        today = timezone.localdate()
        try:
            start = date.fromisoformat(
                request.query_params.get("from") or today.replace(day=1).isoformat()
            )
            end = date.fromisoformat(request.query_params.get("to") or today.isoformat())
        except ValueError:
            raise NotFound() from None
        return Response(services.summary(start, end))


class ExportView(_View):
    rbac_actions = {"get": "EXPORT"}

    def get(self, request):
        content = services.export_csv(request.user, request.query_params)
        response = HttpResponse(content, content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="tcos-ledger.csv"'
        return response
