"""A throwaway record type used only by tests, standing in for future modules."""

import uuid

from django.conf import settings
from django.db import models

from apps.core.models import ONLINE_ONLY
from apps.sync.pending_only import PendingOnlyRecord


class Record(models.Model):
    SYNC_POLICY = ONLINE_ONLY
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    title = models.CharField(max_length=100)
    internal_note = models.CharField(max_length=200, blank=True)
    department = models.ForeignKey(
        "organisation.Department", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )

    class Meta:
        ordering = ["title"]

    RBAC_ASSIGNED_FIELDS = ("assigned_to_id",)
    AUDIT_EXCLUDE_FIELDS = ("internal_note",)  # an opted-in model hides its own sensitive field

    def __str__(self):
        return self.title


class LedgerEntry(PendingOnlyRecord):
    """Stands in for a Phase Two financial record (an expense claim, say) in tests only."""

    SYNC_POLICY = {
        "offline_read": True,
        "offline_write": True,
        "conflict": "NEVER_LAST_WRITE_WINS",
        "classification": "CONFIDENTIAL",
    }
    description = models.CharField(max_length=200)
    amount_tzs = models.BigIntegerField(default=0)

    class Meta(PendingOnlyRecord.Meta):
        ordering = ["-created_at"]
