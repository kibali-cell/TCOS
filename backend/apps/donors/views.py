from datetime import date

from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.api import StandardPagination
from apps.rbac.permissions import RBACPermission

from . import serializers as s
from . import services
from .models import Contribution, Donor, Pledge


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "donors"
    rbac_actions = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


def _page(request, qs, fn):
    paginator = StandardPagination()
    page = paginator.paginate_queryset(qs, request)
    return paginator.get_paginated_response([fn(x) for x in page])


class DonorListView(_View):
    def get(self, request):
        return _page(request, services.donors_queryset(request.query_params), s.donor)

    def post(self, request):
        data = s.DonorInput(data=request.data)
        data.is_valid(raise_exception=True)
        d = services.add_donor(request.user, data.validated_data)
        return Response(s.donor(d, full=True), status=status.HTTP_201_CREATED)


class DonorDetailView(_View):
    def get(self, request, pk):
        d = get_object_or_404(Donor, pk=pk)
        pledges = d.pledges.select_related("donor")
        gifts = d.contributions.select_related("donor", "pledge")
        comms = d.communications.select_related("contribution", "recorded_by")
        return Response(
            s.donor(d, full=True)
            | {
                "pledges": [s.pledge(p) for p in pledges],
                "contributions": [s.contribution(c) for c in gifts],
                "communications": [s.communication(m) for m in comms],
            }
        )

    def patch(self, request, pk):
        d = get_object_or_404(Donor, pk=pk)
        data = s.DonorChangeInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        d = services.change_donor(request.user, d, data.validated_data)
        return Response(s.donor(d, full=True))


class PledgeListView(_View):
    def get(self, request):
        qs = Pledge.objects.select_related("donor")
        if request.query_params.get("donor"):
            qs = qs.filter(donor_id=request.query_params["donor"])
        return _page(request, qs, s.pledge)

    def post(self, request):
        data = s.PledgeInput(data=request.data)
        data.is_valid(raise_exception=True)
        p = services.record_pledge(request.user, data.validated_data)
        return Response(s.pledge(p), status=status.HTTP_201_CREATED)


class PledgeCancelView(_View):
    def post(self, request, pk):
        data = s.ReasonInput(data=request.data)
        data.is_valid(raise_exception=True)
        get_object_or_404(Pledge, pk=pk)
        p = services.cancel_pledge(request.user, pk, data.validated_data["reason"])
        return Response(s.pledge(p))

    rbac_actions = {"post": "EDIT"}


class ContributionListView(_View):
    def get(self, request):
        return _page(request, services.contributions_queryset(request.query_params), s.contribution)

    def post(self, request):
        data = s.ContributionInput(data=request.data)
        data.is_valid(raise_exception=True)
        c = services.record_contribution(request.user, data.validated_data)
        return Response(s.contribution(c), status=status.HTTP_201_CREATED)


class ContributionVoidView(_View):
    rbac_actions = {"post": "EDIT"}

    def post(self, request, pk):
        data = s.ReasonInput(data=request.data)
        data.is_valid(raise_exception=True)
        get_object_or_404(Contribution, pk=pk)
        c = services.void_contribution(request.user, pk, data.validated_data["reason"])
        return Response(s.contribution(c))


class CommunicationView(_View):
    def post(self, request):
        data = s.CommunicationInput(data=request.data)
        data.is_valid(raise_exception=True)
        m = services.log_communication(request.user, data.validated_data)
        return Response(s.communication(m), status=status.HTTP_201_CREATED)


class SummaryView(_View):
    def get(self, request):
        try:
            year = int(request.query_params.get("year") or date.today().year)
        except ValueError:
            year = date.today().year
        return Response(services.summary(year))
