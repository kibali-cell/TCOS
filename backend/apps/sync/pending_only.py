"""The "pending-only" offline policy for financial records (Slice 11, HYBRID_ARCHITECTURE 9.2).

Every Phase Two financial record that may be raised on a device (an expense claim, a payment
voucher, a receipt entry...) must use this, so that the rules cannot differ from one module to
the next:

* a record that arrives from a device is always created as ``PENDING_APPROVAL``, never as
  anything final;
* a device cannot send a status, an approver, an approval time or a number; sending one is
  answered ``REQUIRES_ONLINE`` and nothing is stored;
* a device may edit a record only while it is still pending and is its own;
* the only route to ``APPROVED`` is ``approve_record``, which is an online service function
  that refuses the person who raised the record. The database also refuses an approved record
  with no approver, or whose approver is its own creator.

Usage in a module: inherit ``PendingOnlyRecord``, write a ``create`` and an ``update`` service
function, and register ``pending_only_apply(...)`` as the sync policy's ``apply``. The test
model in ``tests/rbac_testapp`` proves the behaviour; it is not part of the product.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Iterable

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

from .outcomes import APPLIED, ApplyContext, Outcome, Reject, RequiresOnline

PENDING = "PENDING_APPROVAL"
APPROVED = "APPROVED"
REJECTED = "REJECTED"
VOIDED = "VOIDED"
STATUSES = (PENDING, APPROVED, REJECTED, VOIDED)

# A device may never send these, whatever the record is.
SERVER_ONLY = frozenset(
    {
        "status",
        "approved_by",
        "approved_by_id",
        "approved_at",
        "approver",
        "approver_id",
        "number",
        "reference_number",
        "created_offline",
        "origin_device_id",
        "created_by",
        "created_by_id",
        "version",
        "decision",
        "posted",
        "balance",
    }
)


class PendingOnlyRecord(models.Model):
    """Abstract base: the fields and database rules every pending-only record carries."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    status = models.CharField(max_length=20, default=PENDING)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    created_offline = models.BooleanField(default=False)
    origin_device_id = models.UUIDField(null=True, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    version = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        constraints = [
            models.CheckConstraint(
                condition=Q(status__in=STATUSES), name="%(app_label)s_%(class)s_status_valid"
            ),
            # Final means decided by someone: an approved record always names its approver,
            # and the approver is never the person who raised it.
            models.CheckConstraint(
                condition=~Q(status=APPROVED)
                | (Q(approved_by__isnull=False) & ~Q(approved_by=F("created_by"))),
                name="%(app_label)s_%(class)s_approved_by_other",
            ),
        ]


def pending_only_apply(
    *,
    content_fields: Iterable[str],
    create: Callable[..., PendingOnlyRecord],
    update: Callable[..., PendingOnlyRecord],
) -> Callable[[ApplyContext], Outcome]:
    """Build the ``apply`` function for a pending-only record type.

    ``create(user, data, entity_id=..., origin_device_id=...)`` must return the record created
    (or the one already created with that id) with status ``PENDING``;
    ``update(user, record, data)`` edits its content.
    """
    allowed = frozenset(content_fields)

    def apply(ctx: ApplyContext) -> Outcome:
        fields = ctx.changed_fields
        if set(fields) & SERVER_ONLY:
            raise RequiresOnline(
                "online_only",
                "A record raised on a device is always pending. Its status, approver and "
                "numbers are set by the server, so this was not applied.",
            )
        extra = sorted(set(fields) - allowed)
        if extra:
            raise Reject(
                "invalid", f"These fields cannot be sent from a device: {', '.join(extra)}."
            )
        if ctx.operation == "ARCHIVE":
            raise RequiresOnline("online_only", "A financial record is cancelled online only.")
        if ctx.operation == "CREATE":
            row = create(
                ctx.user,
                dict(fields),
                entity_id=ctx.entity_id,
                origin_device_id=getattr(ctx.device, "pk", None),
            )
            if row.status != PENDING:  # a bug in a module's create function must not get through
                raise Reject("server_error", "A record from a device must start as pending.")
            return Outcome(APPLIED, row.version)
        row = ctx.instance
        if row.created_by_id != ctx.user.pk:
            raise Reject("not_creator", "Only the person who raised this can change it.")
        if row.status != PENDING:
            raise Reject("not_pending", "This has been decided and can no longer be changed.")
        update(ctx.user, row, dict(fields))
        row.refresh_from_db()
        return Outcome(APPLIED, row.version)

    return apply


def approve_record(record: PendingOnlyRecord, approver) -> PendingOnlyRecord:
    """The only way a pending-only record becomes final. Online, by someone else.

    A module's own approval workflow calls this from the point where its decision is made.
    """
    if record.created_by_id == approver.pk:
        raise PermissionDenied("You cannot approve a record you raised yourself.")
    if record.status != PENDING:
        raise PermissionDenied("This record has already been decided.")
    record.status = APPROVED
    record.approved_by = approver
    record.approved_at = timezone.now()
    record.save()
    return record
