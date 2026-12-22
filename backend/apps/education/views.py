"""Education API. Without education VIEW (and basic child access) a child's record answers 404.
Reading a record is audited (D-136)."""

from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.audit import events
from apps.audit.service import record as audit
from apps.rbac.permissions import RBACPermission, can

from . import serializers as s
from . import services
from .models import AssessmentType, GradeScale, School


class _View(APIView):
    permission_classes = [RBACPermission]
    rbac_module = "education"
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


EnrolView = _create(s.EnrolInput, services.enrol, s.enrolment)
AssessmentView = _create(s.AssessmentInput, services.add_assessment, s.assessment)
AttendanceView = _create(s.AttendanceInput, services.add_attendance, s.attendance)


class EndEnrolmentView(_View):
    def post(self, request, pk):
        data = s.EndEnrolmentInput(data=request.data)
        data.is_valid(raise_exception=True)
        entry = services.end_enrolment(request.user, pk, **data.validated_data)
        return Response(s.enrolment(entry))


class SchoolView(_View):
    def get(self, request):
        return Response({"results": [s.school(x) for x in School.objects.filter(is_active=True)]})

    def post(self, request):
        data = s.SchoolInput(data=request.data)
        data.is_valid(raise_exception=True)
        return Response(
            s.school(services.add_school(request.user, data.validated_data)),
            status=status.HTTP_201_CREATED,
        )


class AttentionView(_View):
    def get(self, request):
        items = services.needs_attention()
        audit(
            events.EDUCATION_VIEWED,
            actor=request.user,
            object_type="children.Child",
            object_id="",
            metadata={"section": "attention", "returned": len(items)},
        )
        return Response(
            {
                "results": [
                    {
                        "kind": kind,
                        "detail": detail,
                        "child_id": str(child.pk),
                        "admission_number": child.admission_number,
                        "name": f"{child.first_name} {child.last_name}",
                    }
                    for kind, child, detail in items
                ]
            }
        )


class GradeScaleView(_View):
    """The active scale and every earlier version (history is kept). A new version is made
    by posting the complete band list."""

    def get(self, request):
        scales = GradeScale.objects.prefetch_related("bands")
        return Response({"results": [s.grade_scale(g) for g in scales]})

    def post(self, request):
        # Changing the scale is a policy act, so it needs the EDIT right, not just CREATE.
        if not can(request.user, "education", "EDIT"):
            raise PermissionDenied()
        data = s.GradeScaleInput(data=request.data)
        data.is_valid(raise_exception=True)
        v = data.validated_data
        scale, req = services.propose_grade_scale(
            request.user, name=v["name"], reason=v.get("reason", ""), bands=v["bands"]
        )
        return Response(
            {
                **s.grade_scale(scale),
                "request_id": str(req.pk),
                "request_number": req.request_number,
            },
            status=status.HTTP_201_CREATED,
        )


class AssessmentTypeView(_View):
    def get(self, request):
        kinds = AssessmentType.objects.filter(is_active=True)
        return Response({"results": [s.assessment_type(t) for t in kinds]})

    def post(self, request):
        data = s.AssessmentTypeInput(data=request.data)
        data.is_valid(raise_exception=True)
        kind = services.add_assessment_type(request.user, data.validated_data["name"])
        return Response(s.assessment_type(kind), status=status.HTTP_201_CREATED)
