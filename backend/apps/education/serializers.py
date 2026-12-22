from rest_framework import serializers

from apps.children.serializers import basic
from apps.core import documents as store

from . import services
from .models import School


def _name(user):
    return user.full_name if user else None


class SchoolInput(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    level = serializers.ChoiceField(choices=[c for c, _ in School.Level.choices])
    location = serializers.CharField(max_length=160, required=False, allow_blank=True)


class ProfileInput(serializers.Serializer):
    previous_schooling = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    learning_needs = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    support_plan = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    aspirations = serializers.CharField(max_length=4000, required=False, allow_blank=True)
    version = serializers.IntegerField(required=False, min_value=1)


class EnrolInput(serializers.Serializer):
    school = serializers.UUIDField()
    class_name = serializers.CharField(max_length=40)
    year = serializers.IntegerField()
    started_on = serializers.DateField()


class EndEnrolmentInput(serializers.Serializer):
    status = serializers.ChoiceField(choices=["COMPLETED", "TRANSFERRED", "WITHDRAWN"])
    ended_on = serializers.DateField()
    reason = serializers.CharField(max_length=300)


class AssessmentInput(serializers.Serializer):
    enrolment = serializers.UUIDField()
    year = serializers.IntegerField()
    term = serializers.IntegerField(min_value=1, max_value=3)
    assessment_type = serializers.UUIDField()
    subject = serializers.CharField(max_length=80)
    score = serializers.DecimalField(max_digits=6, decimal_places=1, min_value=0)
    max_score = serializers.DecimalField(
        max_digits=6, decimal_places=1, min_value=1, max_value=1000, required=False
    )
    # No "grade" here: the server works it out from the active scale.
    remarks = serializers.CharField(max_length=500, required=False, allow_blank=True)
    corrects = serializers.UUIDField(required=False, allow_null=True)


class BandInput(serializers.Serializer):
    grade = serializers.CharField(max_length=20)
    min_percent = serializers.DecimalField(
        max_digits=5, decimal_places=1, min_value=0, max_value=100
    )
    meaning = serializers.CharField(max_length=80, required=False, allow_blank=True)


class GradeScaleInput(serializers.Serializer):
    name = serializers.CharField(max_length=80)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)
    bands = BandInput(many=True)


class AssessmentTypeInput(serializers.Serializer):
    name = serializers.CharField(max_length=60)


class AttendanceInput(serializers.Serializer):
    enrolment = serializers.UUIDField()
    year = serializers.IntegerField()
    term = serializers.IntegerField(min_value=1, max_value=3)
    days_open = serializers.IntegerField(min_value=0, max_value=200)
    days_present = serializers.IntegerField(min_value=0, max_value=200)
    corrects = serializers.UUIDField(required=False, allow_null=True)


def school(s) -> dict:
    return {
        "id": str(s.pk),
        "name": s.name,
        "level": s.level,
        "level_label": s.get_level_display(),
        "location": s.location,
        "is_active": s.is_active,
    }


def profile(p) -> dict:
    keys = ("previous_schooling", "learning_needs", "support_plan", "aspirations")
    if p is None:
        return {**{k: "" for k in keys}, "version": 0}
    return {**{k: getattr(p, k) for k in keys}, "version": p.version}


def enrolment(e) -> dict:
    return {
        "id": str(e.pk),
        "school": e.school.name,
        "school_id": str(e.school_id),
        "class_name": e.class_name,
        "year": e.year,
        "started_on": e.started_on.isoformat(),
        "status": e.status,
        "status_label": e.get_status_display(),
        "ended_on": e.ended_on.isoformat() if e.ended_on else None,
        "end_reason": e.end_reason,
    }


def assessment(a) -> dict:
    return {
        "id": str(a.pk),
        "enrolment": str(a.enrolment_id),
        "year": a.year,
        "term": a.term,
        "subject": a.subject,
        "assessment_type": a.assessment_type.name if a.assessment_type_id else None,
        "score": str(a.score),
        "max_score": str(a.max_score),
        "percent": round(float(a.score) * 100 / float(a.max_score), 1),
        "grade": a.grade,
        "grade_scale": str(a.grade_scale) if a.grade_scale_id else None,
        "remarks": a.remarks,
        "corrects": str(a.corrects_id) if a.corrects_id else None,
        "author": _name(a.author),
    }


def attendance(a) -> dict:
    return {
        "id": str(a.pk),
        "enrolment": str(a.enrolment_id),
        "year": a.year,
        "term": a.term,
        "days_open": a.days_open,
        "days_present": a.days_present,
        "percent": round(100 * a.days_present / a.days_open) if a.days_open else None,
        "corrects": str(a.corrects_id) if a.corrects_id else None,
        "author": _name(a.author),
    }


def record(child, user) -> dict:
    p = child.education_profile if hasattr(child, "education_profile") else None
    return {
        "child": basic(child),
        "profile": profile(p),
        "enrolments": [enrolment(e) for e in child.enrolments.select_related("school")],
        "assessments": [assessment(a) for a in child.assessments.all()],
        "attendance": [attendance(a) for a in services.latest_attendance(child)],
        "attachments": [
            store.payload(d, user) for d in store.list_for(user, "child_education", child.pk)
        ],
        "can_attach_files": store.PARENTS["child_education"].can_attach(user, child.pk),
    }


def grade_scale(g) -> dict:
    return {
        "id": str(g.pk),
        "name": g.name,
        "version_number": g.version_number,
        "is_active": g.is_active,
        "state": g.state,
        "state_label": g.get_state_display(),
        "reason": g.reason,
        "created_at": g.created_at.isoformat(),
        "bands": [
            {"grade": b.grade, "min_percent": str(b.min_percent), "meaning": b.meaning}
            for b in g.bands.all()
        ],
    }


def assessment_type(t) -> dict:
    return {"id": str(t.pk), "name": t.name}
