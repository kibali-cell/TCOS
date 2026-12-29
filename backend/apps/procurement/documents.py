"""Quotes, invoices and delivery notes attached to a requisition or an order."""

from apps.core import documents as store
from apps.rbac.permissions import can


def _policy(model_name):
    def exists(parent_id):
        from . import models

        return getattr(models, model_name).objects.filter(pk=parent_id).exists()

    return store.ParentPolicy(
        can_view=lambda user, parent_id: can(user, "procurement", "VIEW") and exists(parent_id),
        can_attach=lambda user, parent_id: can(user, "procurement", "CREATE") and exists(parent_id),
        can_archive=lambda user, document: can(user, "procurement", "EDIT"),
        classifications=("CONFIDENTIAL",),
        default_classification="CONFIDENTIAL",
        max_files=15,
    )


store.register_parent("purchase_order", _policy("PurchaseOrder"))
store.register_parent("purchase_requisition", _policy("Requisition"))
store.register_parent("procurement_quotation", _policy("Quotation"))
