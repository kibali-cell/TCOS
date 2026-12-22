"""Receipts and invoices attached to a ledger entry. Finance key only."""

from apps.core import documents as store
from apps.rbac.permissions import can


def _exists(parent_id):
    from .models import LedgerEntry

    return LedgerEntry.objects.filter(pk=parent_id).exists()


store.register_parent(
    "ledger_entry",
    store.ParentPolicy(
        can_view=lambda user, parent_id: can(user, "finance", "VIEW") and _exists(parent_id),
        can_attach=lambda user, parent_id: can(user, "finance", "CREATE") and _exists(parent_id),
        can_archive=lambda user, document: can(user, "finance", "EDIT"),
        classifications=("CONFIDENTIAL",),
        default_classification="CONFIDENTIAL",
        max_files=10,
    ),
)
