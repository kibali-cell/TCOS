"""Who may see what about a child (D-126, D-127).

Three tiers, all enforced here and used by every view:

* BASIC       name, date of birth, sex, admission number, status: anyone with ``children`` VIEW.
* WELFARE     background, guardians, placements, standard notes, plans, documents:
              ``social_welfare`` VIEW.
* RESTRICTED  restricted notes and safeguarding concerns: the safeguarding lead
              (``safeguarding`` VIEW), people the lead has named for that child, and, for a
              concern or note, the person who wrote it. Being the Executive Director, an
              administrator or a social welfare officer gives no automatic access.
"""

from apps.rbac.permissions import can

from .models import RestrictedAccess


def can_see_basic(user) -> bool:
    return can(user, "children", "VIEW")


def can_see_welfare(user) -> bool:
    return can(user, "social_welfare", "VIEW")


def is_safeguarding_lead(user) -> bool:
    return can(user, "safeguarding", "VIEW")


def named_for(user, child) -> bool:
    return RestrictedAccess.objects.filter(child=child, user=user, revoked_at__isnull=True).exists()


def can_see_restricted(user, child) -> bool:
    return is_safeguarding_lead(user) or named_for(user, child)


def can_see_concern(user, concern) -> bool:
    return (
        concern.reported_by_id == user.pk
        or is_safeguarding_lead(user)
        or named_for(user, concern.child)
    )
