"""Medical API. Without medical VIEW every endpoint answers 404 for a child (existence is not
revealed). Reading a child's medical record is audited (D-131)."""

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import events
from apps.audit.service import record as audit
from apps.rbac.permissions import RBACPermission

from . import serializers as s
from . import services


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "medical"
    rbac_actions = {"get": "VIEW", "post": "CREATE", "patch": "EDIT"}


class RecordView(_View):
    def get(self, request, pk):
        child = services.get_child(request.user, pk)
        services.record_view(request.user, child)
        return Response(s.record(child, request.user))


class ProfileView(_View):
    def patch(self, request, pk):
        data = s.ProfileInput(data=request.data, partial=True)
        data.is_valid(raise_exception=True)
        services.get_child(request.user, pk)
        p = services.update_profile(request.user, pk, data.validated_data)
        return Response(s.profile(p))


def _create(serializer, service, render):
    class Create(_View):
        def post(self, request, pk):
            data = serializer(data=request.data)
            data.is_valid(raise_exception=True)
            services.get_child(request.user, pk)
            entry = service(request.user, pk, data.validated_data)
            return Response(render(entry), status=status.HTTP_201_CREATED)

    return Create


ConsultationView = _create(s.ConsultationInput, services.add_consultation, s.consultation)
ImmunisationView = _create(s.ImmunisationInput, services.add_immunisation, s.immunisation)
MeasurementView = _create(s.MeasurementInput, services.add_measurement, s.measurement)
MedicationView = _create(s.MedicationInput, services.prescribe, s.medication)


class StopMedicationView(_View):
    def post(self, request, pk):
        data = s.StopInput(data=request.data)
        data.is_valid(raise_exception=True)
        entry = services.stop_medication(request.user, pk, **data.validated_data)
        return Response(s.medication(entry))


class DueView(_View):
    """What needs attention in the next 30 days, across all children."""

    def get(self, request):
        items = services.due_soon()
        audit(
            events.MEDICAL_VIEWED,
            actor=request.user,
            object_type="children.Child",
            object_id="",
            metadata={"section": "due", "returned": len(items)},
        )
        return Response(
            {
                "results": [
                    {
                        "kind": kind,
                        "due_on": due.isoformat(),
                        "detail": detail,
                        "child_id": str(child.pk),
                        "admission_number": child.admission_number,
                        "name": f"{child.first_name} {child.last_name}",
                    }
                    for kind, due, child, detail in items
                ]
            }
        )
