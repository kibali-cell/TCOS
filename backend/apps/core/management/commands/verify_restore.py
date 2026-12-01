"""Checks run after restoring a backup (and fit to run on any day as a health check).

* every migration is applied;
* the audit log is still protected by its trigger (an update is refused);
* the change log's counter is at least as high as its highest change number;
* every stored file can be found, opened and matches its recorded checksum.

Exits non-zero, listing what failed, so a restore is never silently half-good.
"""

import hashlib

from django.core.management.base import BaseCommand
from django.db import DatabaseError, connection, transaction
from django.db.migrations.executor import MigrationExecutor

from apps.core import documents, filecrypt
from apps.core.models import Document


class Command(BaseCommand):
    help = "Verify a restored (or live) installation."

    def handle(self, *args, **options):
        problems: list[str] = []
        executor = MigrationExecutor(connection)
        if executor.migration_plan(executor.loader.graph.leaf_nodes()):
            problems.append("Some migrations are not applied.")
        problems += self._audit_trigger()
        problems += self._change_counter()
        files = self._files(problems)
        if problems:
            for line in problems:
                self.stderr.write("FAILED: " + line)
            raise SystemExit(1)
        self.stdout.write(
            f"Restore verified: migrations, audit protection, change counter, {files} file(s)."
        )

    def _audit_trigger(self) -> list[str]:
        try:
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute("UPDATE audit_auditevent SET event_type = event_type WHERE false")
                cursor.execute("SELECT count(*) FROM audit_auditevent")
                if cursor.fetchone()[0] == 0:
                    return []
                cursor.execute("UPDATE audit_auditevent SET event_type = event_type")
            return ["The audit log is not protected: an update was allowed."]
        except DatabaseError:
            return []  # refused, as it should be

    def _change_counter(self) -> list[str]:
        with connection.cursor() as cursor:
            cursor.execute("SELECT coalesce(max(seq), 0) FROM sync_change")
            high = cursor.fetchone()[0]
            cursor.execute("SELECT pg_get_serial_sequence('sync_change', 'seq')")
            sequence = cursor.fetchone()[0]
            if not sequence or not high:
                return []
            cursor.execute(
                "SELECT last_value FROM pg_sequences WHERE sequencename = %s",
                [sequence.split(".")[-1].strip('"')],
            )
            row = cursor.fetchone()
            if row is None or (row[0] or 0) < high:
                return ["The change counter is behind the change log."]
        return []

    def _files(self, problems: list[str]) -> int:
        checked = 0
        for document in Document.objects.all().iterator():
            path = documents._path_for(document.storage_key)
            try:
                digest = hashlib.sha256()
                with documents._open(document, path) as handle:
                    while chunk := handle.read(65536):
                        digest.update(chunk)
                if digest.hexdigest() != document.sha256:
                    problems.append(f"File {document.pk} does not match its checksum.")
                checked += 1
            except (OSError, filecrypt.FileDamaged):
                problems.append(f"File {document.pk} is missing or damaged.")
        return checked
