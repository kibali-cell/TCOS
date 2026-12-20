"""Files attached to a child's medical record (lab results, referral letters, scans).
Medical-tier access only (D-130); the welfare team cannot open them."""

from apps.core import documents as store
from apps.rbac.permissions import can


def _exists(parent_id):
    from apps.children.models import Child

    return Child.objects.filter(pk=parent_id).exists()


store.register_parent(
    "child_medical",
    store.ParentPolicy(
        can_view=lambda user, parent_id: can(user, "medical", "VIEW") and _exists(parent_id),
        can_attach=lambda user, parent_id: can(user, "medical", "CREATE") and _exists(parent_id),
        can_archive=lambda user, document: can(user, "medical", "EDIT"),
        classifications=("CONFIDENTIAL",),
        default_classification="CONFIDENTIAL",
        max_files=50,
    ),
)
