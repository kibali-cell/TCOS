"""Files attached to a child (birth certificate, court papers, photo) use the encrypted,
virus-scanned document store from Phase One. Needs welfare-tier access (D-126)."""

from apps.core import documents as store
from apps.rbac.permissions import can


def _exists(parent_id):
    from .models import Child

    return Child.objects.filter(pk=parent_id).exists()


store.register_parent(
    "child",
    store.ParentPolicy(
        can_view=lambda user, parent_id: can(user, "social_welfare", "VIEW") and _exists(parent_id),
        can_attach=lambda user, parent_id: (
            can(user, "social_welfare", "CREATE") and _exists(parent_id)
        ),
        can_archive=lambda user, document: can(user, "social_welfare", "EDIT"),
        classifications=("CONFIDENTIAL",),
        default_classification="CONFIDENTIAL",
        max_files=30,
    ),
)
