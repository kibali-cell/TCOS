"""Make every device resynchronise from scratch after the database was restored from a backup.

A restored database may be BEHIND what devices were last told: records created after the backup
no longer exist, and the server's counters have gone back. Devices must not go on from their old
position. This command forgets what each device was sent and resets the counters, so each
device's next pull is answered with a full snapshot that replaces its synchronised copies. Changes
still waiting in a device's queue are pushed as normal (a change the restored database already
knows is recognised by its id and not applied twice).

What cannot be recovered: anything the server accepted after the backup was taken. Devices that
held it will lose it from view; the people involved should be told (docs/ADMIN_SETUP.md).
"""

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.audit import events as audit_events
from apps.audit.service import record as audit
from apps.sync.models import Delivered, DeviceCursor


class Command(BaseCommand):
    help = "After restoring a backup: make all devices resynchronise from a fresh snapshot."

    @transaction.atomic
    def handle(self, *args, **options):
        forgotten, _ = Delivered.objects.all().delete()
        reset = DeviceCursor.objects.update(epoch=0)
        audit(
            audit_events.SYNC_RESTORE_RESET,
            actor=None,
            object_type="sync.DeviceCursor",
            metadata={"devices_reset": reset, "delivery_records_cleared": forgotten},
        )
        self.stdout.write(
            f"{reset} device(s) will resynchronise from a fresh snapshot "
            f"({forgotten} delivery record(s) cleared)."
        )
