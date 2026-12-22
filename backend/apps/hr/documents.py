"""HR documents (contracts, certificates) attached to an employee. HR key only; the Executive
Director, who may see the basic directory, may not open the files."""

from apps.core import documents as store
from apps.rbac.permissions import can


def _exists(parent_id):
    from .models import Employee

    return Employee.objects.filter(pk=parent_id).exists()


store.register_parent(
    "employee",
    store.ParentPolicy(
        can_view=lambda user, parent_id: can(user, "hr", "EDIT") and _exists(parent_id),
        can_attach=lambda user, parent_id: can(user, "hr", "CREATE") and _exists(parent_id),
        can_archive=lambda user, document: can(user, "hr", "EDIT"),
        classifications=("CONFIDENTIAL",),
        default_classification="CONFIDENTIAL",
        max_files=20,
    ),
)
