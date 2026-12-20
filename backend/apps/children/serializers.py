"""Input shapes (content only, never authority) and the tiered output shapes."""

from rest_framework import serializers

from apps.core import documents as store

from . import access
from .models import Child, Placement


class ChildInput(serializers.Serializer):
    first_name = serializers.CharField(max_length=80, required=False)
    last_name = serializers.CharField(max_length=80, required=False)
    date_of_birth = serializers.DateField(required=False)
    dob_estimated = serializers.BooleanField(required=False)
    sex = serializers.ChoiceField(choices=["F", "M"], required=False)
    background = serializers.CharField(required=False, allow_blank=True, max_length=10000)
    version = serializers.IntegerField(required=False, min_value=1)


class ChildCreateInput(ChildInput):
    first_name = serializers.CharField(max_length=80)
    last_name = serializers.CharField(max_length=80)
    date_of_birth = serializers.DateField()
    sex = serializers.ChoiceField(choices=["F", "M"])


class AdmissionInput(serializers.Serializer):
    target_status = serializers.ChoiceField(choices=["RESIDENTIAL", "OUTREACH"])
    admission_date = serializers.DateField()
    reason = serializers.CharField(max_length=1000)


class ExitInput(serializers.Serializer):
    target_status = serializers.ChoiceField(choices=["REINTEGRATED", "EXITED"])
    exit_date = serializers.DateField()
    reason = serializers.CharField(max_length=1000)


class GuardianInput(serializers.Serializer):
    name = serializers.CharField(max_length=160)
    relationship = serializers.CharField(max_length=80)
    phone = serializers.CharField(max_length=40, required=False, allow_blank=True)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    is_primary = serializers.BooleanField(required=False)
    notes = serializers.CharField(max_length=500, required=False, allow_blank=True)


class PlacementInput(serializers.Serializer):
    kind = serializers.ChoiceField(choices=[c for c, _ in Placement.Kind.choices])
    start_date = serializers.DateField()
    end_date = serializers.DateField(required=False, allow_null=True)
    place = serializers.CharField(max_length=200, required=False, allow_blank=True)
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True)


class NoteInput(serializers.Serializer):
    category = serializers.CharField(max_length=40)
    text = serializers.CharField(max_length=10000)
    level = serializers.ChoiceField(choices=["STANDARD", "RESTRICTED"], required=False)
    corrects = serializers.UUIDField(required=False, allow_null=True)


class PlanInput(serializers.Serializer):
    title = serializers.CharField(max_length=160)
    goals = serializers.CharField(max_length=10000)
    start_date = serializers.DateField()
    review_due = serializers.DateField()


class ReviewInput(serializers.Serializer):
    reviewed_on = serializers.DateField()
    outcome = serializers.CharField(max_length=10000)
    next_review = serializers.DateField(required=False, allow_null=True)
    close = serializers.BooleanField(required=False)


class ConcernInput(serializers.Serializer):
    category = serializers.CharField(max_length=40)
    summary = serializers.CharField(max_length=10000)


class ConcernUpdateInput(serializers.Serializer):
    text = serializers.CharField(max_length=10000)
    status = serializers.ChoiceField(choices=["UNDER_REVIEW", "CLOSED"], required=False)


class AccessInput(serializers.Serializer):
    user = serializers.CharField(max_length=150)  # the person's username (or id)
    reason = serializers.CharField(max_length=300)


def _name(user):
    return user.full_name if user else None


def basic(child: Child) -> dict:
    return {
        "id": str(child.pk),
        "admission_number": child.admission_number,
        "first_name": child.first_name,
        "last_name": child.last_name,
        "date_of_birth": child.date_of_birth.isoformat(),
        "dob_estimated": child.dob_estimated,
        "sex": child.sex,
        "status": child.status,
        "status_label": child.get_status_display(),
        "admitted_on": child.admitted_on.isoformat() if child.admitted_on else None,
        "version": child.version,
    }


def detail(child: Child, user) -> dict:
    data = basic(child)
    welfare = access.can_see_welfare(user)
    data["tiers"] = {
        "welfare": welfare,
        "restricted": access.can_see_restricted(user, child),
        "safeguarding_lead": access.is_safeguarding_lead(user),
    }
    if welfare:
        data.update(
            {
                "background": child.background,
                "exited_on": child.exited_on.isoformat() if child.exited_on else None,
                "exit_reason": child.exit_reason,
                "guardians": [
                    {
                        "id": str(g.pk),
                        "name": g.name,
                        "relationship": g.relationship,
                        "phone": g.phone,
                        "address": g.address,
                        "is_primary": g.is_primary,
                        "notes": g.notes,
                    }
                    for g in child.guardians.filter(is_archived=False).order_by(
                        "-is_primary", "name"
                    )
                ],
                "placements": [
                    {
                        "id": str(p.pk),
                        "kind": p.kind,
                        "kind_label": p.get_kind_display(),
                        "start_date": p.start_date.isoformat(),
                        "end_date": p.end_date.isoformat() if p.end_date else None,
                        "place": p.place,
                        "reason": p.reason,
                    }
                    for p in child.placements.all()
                ],
                "attachments": [
                    store.payload(d, user) for d in store.list_for(user, "child", child.pk)
                ],
                "can_attach_files": store.PARENTS["child"].can_attach(user, child.pk),
            }
        )
    return data


def note(n) -> dict:
    return {
        "id": str(n.pk),
        "level": n.level,
        "category": n.category,
        "text": n.text,
        "corrects": str(n.corrects_id) if n.corrects_id else None,
        "author": _name(n.author),
        "created_at": n.created_at.isoformat(),
    }


def plan(p) -> dict:
    return {
        "id": str(p.pk),
        "title": p.title,
        "goals": p.goals,
        "start_date": p.start_date.isoformat(),
        "review_due": p.review_due.isoformat(),
        "status": p.status,
        "created_by": _name(p.created_by),
        "reviews": [
            {
                "id": str(r.pk),
                "reviewed_on": r.reviewed_on.isoformat(),
                "outcome": r.outcome,
                "next_review": r.next_review.isoformat() if r.next_review else None,
                "reviewer": _name(r.reviewer),
            }
            for r in p.reviews.all()
        ],
    }


def concern(c) -> dict:
    return {
        "id": str(c.pk),
        "category": c.category,
        "summary": c.summary,
        "status": c.status,
        "reported_by": _name(c.reported_by),
        "reported_at": c.reported_at.isoformat(),
        "closed_at": c.closed_at.isoformat() if c.closed_at else None,
        "outcome": c.outcome,
        "updates": [
            {"text": u.text, "author": _name(u.author), "created_at": u.created_at.isoformat()}
            for u in c.updates.all()
        ],
    }
