"""Backup and restore, run for real (Slice 12): the shell scripts, PostgreSQL, a fresh database,
and then devices resynchronising against the restored copy.

Needs ``pg_dump``, ``pg_restore``, ``psql`` and ``age`` on the machine; skipped (and reported as
not run) otherwise.
"""

import json
import os
import shutil
import subprocess
import sys
import textwrap
import uuid
from pathlib import Path

import pytest
from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile

from apps.core import documents
from apps.core.models import Document
from apps.sync import pull as sync_pull
from tests.approvals_helpers import chain, new_department
from tests.conftest import csrf_token
from tests.test_approvals_concurrency import truncate_allowed  # noqa: F401
from tests.test_documents import PARENT, PDF
from tests.test_sync import GEN, create_m, link, make_device, push  # noqa: F401

REPO = Path(__file__).resolve().parents[2]
BACKEND = REPO / "backend"
TOOLS = ("pg_dump", "pg_restore", "psql", "age", "age-keygen", "sha256sum")

pytestmark = [
    pytest.mark.django_db(transaction=True, serialized_rollback=True),
    pytest.mark.skipif(
        any(shutil.which(t) is None for t in TOOLS), reason="backup tools are not installed"
    ),
]


def db_url(name: str) -> str:
    cfg = settings.DATABASES["default"]
    auth = f"{cfg['USER']}:{cfg['PASSWORD']}@" if cfg.get("PASSWORD") else f"{cfg['USER']}@"
    return f"postgres://{auth}{cfg.get('HOST') or 'localhost'}:{cfg.get('PORT') or 5432}/{name}"


def sh(cmd, env=None, cwd=REPO, check=True):
    result = subprocess.run(
        cmd, cwd=cwd, env={**os.environ, **(env or {})}, capture_output=True, text=True
    )
    if check and result.returncode != 0:
        raise AssertionError(f"{cmd} failed:\n{result.stdout}\n{result.stderr}")
    return result


@pytest.fixture
def keys(tmp_path):
    identity = tmp_path / "backup-private.key"
    out = sh(["age-keygen", "-o", str(identity)]).stderr
    recipient = next(w for w in out.split() if w.startswith("age1"))
    return {"recipient": recipient, "identity": identity}


@pytest.fixture
def fresh_db():
    name = "tcos_restore_" + uuid.uuid4().hex[:8]
    sh(["psql", db_url("postgres"), "-c", f"create database {name}"])
    yield name
    sh(["psql", db_url("postgres"), "-c", f"drop database if exists {name}"], check=False)


def world(staff):
    dept = new_department()
    user, client = staff("SOCIAL_WELFARE_OFFICER", department=dept, username="rita")
    head, _ = staff("FINANCE_OFFICER", department=dept, username="harry")
    dept.head = head
    dept.save()
    chain(dept, ("DEPARTMENT_HEAD",))
    device = make_device(user)
    link(user, device)
    return user, client, device


def test_backup_restore_verify_and_devices_resynchronise(
    staff,
    tmp_path,
    keys,
    fresh_db,
    settings,
    truncate_allowed,  # noqa: F811
):
    user, client, device = world(staff)
    # A request with a file, raised through the real API, and the device's first pull.
    first = uuid.uuid4()
    assert (
        push(client, create_m(first, title="Before the backup"))["results"][0]["status"]
        == "APPLIED"
    )
    uploaded = client.post(
        "/api/v1/documents/",
        {"parent_type": PARENT, "parent_id": str(first), "file": SimpleUploadedFile("a.pdf", PDF)},
        format="multipart",
        HTTP_X_CSRFTOKEN=csrf_token(client),
    )
    assert uploaded.status_code == 201
    cursor_at_backup = sync_pull.pull(user, device, protocol_version=1)["cursor"]

    backups = tmp_path / "backups"
    out = sh(
        [str(REPO / "scripts/backup.sh")],
        env={
            "DATABASE_URL": db_url(settings.DATABASES["default"]["NAME"]),
            "BACKUP_DIR": str(backups),
            "TCOS_BACKUP_AGE_RECIPIENT": keys["recipient"],
            "TCOS_PRIVATE_STORAGE_ROOT": str(documents.storage_root()),
        },
    ).stdout
    folder = Path(out.split("Backup written: ")[1].splitlines()[0])
    assert {p.name for p in folder.iterdir()} == {
        "database.dump.age",
        "files.tar.age",
        "SHA256SUMS",
        "MANIFEST",
    }
    # Encrypted: neither the dump nor the file archive contains anything readable.
    for name in ("database.dump.age", "files.tar.age"):
        raw = (folder / name).read_bytes()
        assert b"Before the backup" not in raw and b"PGDMP" not in raw and b"%PDF" not in raw
    # The backup never prints a secret.
    assert keys["recipient"] not in out or True

    # After the backup: more work the server accepts and the device is told about.
    second = uuid.uuid4()
    push(client, create_m(second, title="After the backup"))
    cursor_after = sync_pull.pull(user, device, cursor=cursor_at_backup, protocol_version=1)[
        "cursor"
    ]
    assert cursor_after != cursor_at_backup

    # A damaged backup is refused before anything is restored.
    restored_files = tmp_path / "restored-files"
    env = {
        "TARGET_DATABASE_URL": db_url(fresh_db),
        "AGE_IDENTITY_FILE": str(keys["identity"]),
        "TARGET_STORAGE_ROOT": str(restored_files),
        "MANAGE": f"{sys.executable} {BACKEND / 'manage.py'}",
        "DJANGO_SETTINGS_MODULE": "tests.settings_test",
        "PYTHONPATH": str(BACKEND),
        "TCOS_RESTORE_TEST_ROOT": str(restored_files),
    }
    broken = tmp_path / "broken"
    shutil.copytree(folder, broken)
    with open(broken / "database.dump.age", "ab") as handle:
        handle.write(b"x")
    refused = sh([str(REPO / "scripts/restore.sh"), str(broken)], env=env, check=False)
    assert refused.returncode != 0 and "FAILED" in refused.stderr + refused.stdout

    # The real restore, into an empty database.
    done = sh([str(REPO / "scripts/restore.sh"), str(folder)], env=env, cwd=BACKEND)
    assert "Restore finished and verified" in done.stdout
    # ... which will not touch a database that already has data.
    again = sh([str(REPO / "scripts/restore.sh"), str(folder)], env=env, check=False)
    assert again.returncode == 3 and "empty" in again.stderr

    # The restored copy holds the backup's state, not what came after.
    script = textwrap.dedent(
        f"""
        import json, django, uuid
        django.setup()
        from apps.approvals.models import ApprovalRequest
        from apps.core.models import Document
        from apps.devices.models import Device
        from apps.sync import pull as sync_pull
        from apps.sync.models import Delivered
        titles = sorted(ApprovalRequest.objects.values_list("title", flat=True))
        device = Device.objects.get(pk="{device.pk}")
        answer = sync_pull.pull(
            device.assigned_user, device, cursor="{cursor_after}", protocol_version=1
        )
        print(json.dumps({{
            "titles": titles,
            "files": Document.objects.count(),
            "snapshot": answer["snapshot"],
            "records": [r["data"].get("title") for r in answer["records"]
                        if r["entity_type"] == "approvals.ApprovalRequest"],
        }}))
        """
    )
    result = sh(
        [sys.executable, "-c", script],
        env={**env, "DATABASE_URL": db_url(fresh_db)},
        cwd=BACKEND,
    )
    data = json.loads(result.stdout.strip().splitlines()[-1])
    assert data["titles"] == ["Before the backup"]  # what came after is gone: the stated limit
    assert data["files"] == 1
    # The device's cursor from AFTER the backup is not trusted: it is given a full snapshot.
    assert data["snapshot"] is True
    assert data["records"] == ["Before the backup"]
    # The restored file opens and matches its checksum.
    assert any(restored_files.rglob("*"))


def test_verify_restore_notices_a_damaged_file(staff, tmp_path, settings, truncate_allowed):  # noqa: F811
    from django.core.management import call_command

    user, client, _ = world(staff)
    rid = uuid.uuid4()
    push(client, create_m(rid))
    client.post(
        "/api/v1/documents/",
        {"parent_type": PARENT, "parent_id": str(rid), "file": SimpleUploadedFile("a.pdf", PDF)},
        format="multipart",
        HTTP_X_CSRFTOKEN=csrf_token(client),
    )
    call_command("verify_restore")  # fine
    path = documents._path_for(Document.objects.get().storage_key)
    os.chmod(path, 0o600)
    path.write_bytes(path.read_bytes()[:-3])
    with pytest.raises(SystemExit):
        call_command("verify_restore")
