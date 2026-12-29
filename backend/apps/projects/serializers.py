from datetime import date

from rest_framework import serializers

from . import services


class ProjectInput(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    objective = serializers.CharField(max_length=1000)
    department = serializers.UUIDField(required=False, allow_null=True)
    planned_start = serializers.DateField()
    planned_end = serializers.DateField()
    budget_tzs = serializers.IntegerField(
        min_value=0, max_value=100_000_000_000, required=False, allow_null=True
    )
    beneficiary_estimate = serializers.IntegerField(
        min_value=0, max_value=100_000, required=False, allow_null=True
    )


class ProjectChangeInput(ProjectInput):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        for f in self.fields.values():
            f.required = False


class ClosureInput(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=["COMPLETED", "TERMINATED"])
    note = serializers.CharField(max_length=1000)


class ReasonInput(serializers.Serializer):
    reason = serializers.CharField(max_length=1000)


class MilestoneInput(serializers.Serializer):
    project = serializers.UUIDField()
    title = serializers.CharField(max_length=160)
    due_date = serializers.DateField()


class MilestoneActionInput(serializers.Serializer):
    action = serializers.ChoiceField(choices=["complete", "drop"])
    note = serializers.CharField(max_length=300, required=False, allow_blank=True)


class NoteInput(serializers.Serializer):
    project = serializers.UUIDField()
    text = serializers.CharField(max_length=1000)
    percent_complete = serializers.IntegerField(
        min_value=0, max_value=100, required=False, allow_null=True
    )


def milestone(m) -> dict:
    return {
        "id": str(m.pk),
        "title": m.title,
        "due_date": m.due_date.isoformat(),
        "status": m.status,
        "status_label": m.get_status_display(),
        "completed_on": m.completed_on.isoformat() if m.completed_on else None,
        "note": m.note,
        "overdue": m.status == "PENDING" and m.due_date < date.today(),
    }


def note(n) -> dict:
    return {
        "id": str(n.pk),
        "text": n.text,
        "percent_complete": n.percent_complete,
        "recorded_by": n.recorded_by.full_name,
        "created_at": n.created_at.isoformat(),
    }


def project(p, full=False) -> dict:
    row = {
        "id": str(p.pk),
        "number": p.number,
        "title": p.title,
        "status": p.status,
        "status_label": p.get_status_display(),
        "manager": p.manager.full_name,
        "department": p.department.name if p.department_id else None,
        "planned_start": p.planned_start.isoformat(),
        "planned_end": p.planned_end.isoformat(),
        "budget_tzs": p.budget_tzs,
        "request_id": str(p.approval_request) if p.approval_request else None,
    }
    if full:
        notes = list(p.notes.select_related("recorded_by"))
        row |= {
            "objective": p.objective,
            "actual_start": p.actual_start.isoformat() if p.actual_start else None,
            "closed_on": p.closed_on.isoformat() if p.closed_on else None,
            "closing_note": p.closing_note,
            "beneficiary_estimate": p.beneficiary_estimate,
            "spent_tzs": services.spent_tzs(p),
            "percent_complete": next(
                (n.percent_complete for n in notes if n.percent_complete is not None), None
            ),
            "milestones": [milestone(m) for m in p.milestones.all()],
            "notes": [note(n) for n in notes],
        }
    return row
