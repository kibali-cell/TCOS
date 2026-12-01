"""Seal any uploaded file that was stored in plain form before Slice 12.

Safe to run again: files already sealed are skipped. Each file is sealed beside the original,
checked by reading it back and comparing its checksum, and only then does it replace the
original. Run it once after upgrading, with the application stopped or idle.
"""

import hashlib
import os

from django.core.management.base import BaseCommand

from apps.core import documents, filecrypt
from apps.core.models import Document


class Command(BaseCommand):
    help = "Encrypt uploaded files that were stored unencrypted."

    def handle(self, *args, **options):
        done = skipped = failed = 0
        for document in Document.objects.filter(encrypted=False).iterator():
            path = documents._path_for(document.storage_key)
            if not path.exists():
                self.stderr.write(f"Missing on disk, skipped: {document.pk}")
                failed += 1
                continue
            sealed = path.with_suffix(".sealing")
            try:
                filecrypt.encrypt_file(path, sealed, document.storage_key)
                digest = hashlib.sha256()
                with filecrypt.open_decrypted(sealed, document.storage_key) as handle:
                    while chunk := handle.read(65536):
                        digest.update(chunk)
                if digest.hexdigest() != document.sha256:
                    raise filecrypt.FileDamaged("checksum differs after sealing")
                os.replace(sealed, path)
                Document.objects.filter(pk=document.pk).update(encrypted=True)
                done += 1
            except Exception as exc:  # report and carry on; the original is untouched
                sealed.unlink(missing_ok=True)
                self.stderr.write(f"Could not seal {document.pk}: {exc}")
                failed += 1
        skipped = Document.objects.filter(encrypted=True).count() - done
        self.stdout.write(f"Sealed {done}, already sealed {skipped}, failed {failed}.")
        if failed:
            raise SystemExit(1)
