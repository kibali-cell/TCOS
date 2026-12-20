"""Files attached to a child's education record (report cards, certificates, admission letters).
Education-tier access only (D-136)."""

from apps.core import documents as store
from apps.rbac.permissions import can


def _exists(parent_id):
    from apps.children.models import Child

    return Child.objects.filter(pk=parent_id).exists()


store.register_parent(
    "child_education",
    store.ParentPolicy(
        can_view=lambda user, parent_id: can(user, "education", "VIEW") and _exists(parent_id),
        can_attach=lambda user, parent_id: can(user, "education", "CREATE") and _exists(parent_id),
        can_archive=lambda user, document: can(user, "education", "EDIT"),
        classifications=("CONFIDENTIAL",),
        default_classification="CONFIDENTIAL",
        max_files=50,
    ),
)
