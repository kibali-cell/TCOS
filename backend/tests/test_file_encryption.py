"""Encryption at rest for uploaded files (Slice 12)."""

import hashlib
import os
import socket
import struct
import threading
from pathlib import Path

import pytest
from django.core.management import call_command

from apps.core import documents, filecrypt, scanning
from apps.core.models import Document
from tests.test_documents import DOCS, PDF, listing, upload, world  # noqa: F401

pytestmark = pytest.mark.django_db

SECRET = b"SENTINEL-child-welfare-note-5521"


def sealed_pdf():
    return PDF + SECRET


def stored_path():
    return documents._path_for(Document.objects.get().storage_key)


# --- the format ----------------------------------------------------------------------------


@pytest.mark.parametrize("size", [1, 65535, 65536, 65537, 131072, 200_000])
def test_round_trip_at_chunk_boundaries(tmp_path, size):
    source, target = tmp_path / "plain", tmp_path / "sealed"
    data = os.urandom(size)
    source.write_bytes(data)
    filecrypt.encrypt_file(source, target, "k" * 32)
    # A one-byte plaintext can occur in the ciphertext by chance, so only look for longer runs.
    assert target.read_bytes()[:4] == b"TCF1"
    assert size < 16 or data[:32] not in target.read_bytes()
    with filecrypt.open_decrypted(target, "k" * 32) as handle:
        assert handle.read() == data


def test_the_same_content_seals_differently_each_time(tmp_path):
    source = tmp_path / "plain"
    source.write_bytes(b"x" * 1000)
    filecrypt.encrypt_file(source, tmp_path / "a", "k" * 32)
    filecrypt.encrypt_file(source, tmp_path / "b", "k" * 32)
    assert (tmp_path / "a").read_bytes() != (tmp_path / "b").read_bytes()


def damaged(tmp_path, mutate):
    source, target = tmp_path / "plain", tmp_path / "sealed"
    source.write_bytes(os.urandom(150_000))
    filecrypt.encrypt_file(source, target, "k" * 32)
    raw = bytearray(target.read_bytes())
    raw = mutate(raw)
    target.write_bytes(bytes(raw))
    return target


@pytest.mark.parametrize(
    "mutate",
    [
        lambda raw: raw.__setitem__(100, raw[100] ^ 1) or raw,  # a flipped bit
        lambda raw: raw[: len(raw) - 70_000],  # cut short at a chunk boundary
        lambda raw: raw[:-1],  # last byte missing
        lambda raw: raw + b"extra",  # extra bytes
        lambda raw: (
            raw[:12]
            + raw[12 + 65536 + 16 : 12 + 2 * (65536 + 16)]
            + raw[12 : 12 + 65536 + 16]
            + raw[12 + 2 * (65536 + 16) :]
        ),  # chunks swapped
    ],
)
def test_any_damage_is_detected(tmp_path, mutate):
    target = damaged(tmp_path, mutate)
    with pytest.raises(filecrypt.FileDamaged):
        with filecrypt.open_decrypted(target, "k" * 32) as handle:
            handle.read()


def test_a_sealed_file_copied_under_another_name_will_not_open(tmp_path):
    source, target = tmp_path / "plain", tmp_path / "sealed"
    source.write_bytes(b"hello" * 100)
    filecrypt.encrypt_file(source, target, "a" * 32)
    with pytest.raises(filecrypt.FileDamaged):
        with filecrypt.open_decrypted(target, "b" * 32) as handle:
            handle.read()


def test_the_wrong_key_will_not_open_it(tmp_path, settings):
    source, target = tmp_path / "plain", tmp_path / "sealed"
    source.write_bytes(b"hello" * 100)
    filecrypt.encrypt_file(source, target, "a" * 32)
    settings.TCOS_ENCRYPTION_KEY = "A" * 43  # a different 32-byte key
    with pytest.raises(filecrypt.FileDamaged):
        with filecrypt.open_decrypted(target, "a" * 32) as handle:
            handle.read()


# --- through the application ---------------------------------------------------------------


def test_an_uploaded_file_is_unreadable_on_disk_and_downloads_intact(world):  # noqa: F811
    doc_id = upload(world["rc"], world["request"].pk, content=sealed_pdf()).json()["id"]
    row = Document.objects.get()
    assert row.encrypted is True
    on_disk = stored_path().read_bytes()
    assert SECRET not in on_disk and b"%PDF" not in on_disk
    # No stray plain copy is left in the storage folder.
    everything = b"".join(
        p.read_bytes() for p in Path(documents.storage_root()).rglob("*") if p.is_file()
    )
    assert SECRET not in everything
    response = world["rc"].get(f"{DOCS}{doc_id}/download/")
    assert response.status_code == 200
    assert b"".join(response.streaming_content) == sealed_pdf()
    assert row.sha256 == hashlib.sha256(sealed_pdf()).hexdigest()  # the checksum is of the content


def test_a_tampered_sealed_file_is_refused(world):  # noqa: F811
    doc_id = upload(world["rc"], world["request"].pk, content=sealed_pdf()).json()["id"]
    path = stored_path()
    os.chmod(path, 0o600)
    raw = bytearray(path.read_bytes())
    raw[20] ^= 1
    path.write_bytes(bytes(raw))
    assert world["rc"].get(f"{DOCS}{doc_id}/download/").status_code == 400


def test_old_plain_files_are_sealed_by_the_command_and_still_download(world):  # noqa: F811
    doc_id = upload(world["rc"], world["request"].pk, content=sealed_pdf()).json()["id"]
    row = Document.objects.get()
    path = stored_path()
    os.chmod(path, 0o600)
    path.write_bytes(sealed_pdf())  # as stored before Slice 12
    Document.objects.filter(pk=row.pk).update(encrypted=False)
    assert b"".join(world["rc"].get(f"{DOCS}{doc_id}/download/").streaming_content) == sealed_pdf()
    call_command("encrypt_stored_files")
    assert Document.objects.get().encrypted is True
    assert SECRET not in path.read_bytes()
    assert b"".join(world["rc"].get(f"{DOCS}{doc_id}/download/").streaming_content) == sealed_pdf()
    call_command("encrypt_stored_files")  # safe to repeat


# --- the virus scanner, against a server speaking the real clamd protocol -------------------


class FakeClamd(threading.Thread):
    """Speaks clamd's INSTREAM protocol: answers FOUND if the stream holds the marker."""

    def __init__(self, marker=b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE"):
        super().__init__(daemon=True)
        self.marker = marker
        self.server = socket.socket()
        self.server.bind(("127.0.0.1", 0))
        self.server.listen(1)
        self.port = self.server.getsockname()[1]

    def run(self):
        conn, _ = self.server.accept()
        with conn:
            command = b""
            while not command.endswith(b"\0"):
                command += conn.recv(1)
            assert command == b"zINSTREAM\0"
            body = b""
            while True:
                (length,) = struct.unpack(">I", conn.recv(4, socket.MSG_WAITALL))
                if length == 0:
                    break
                body += conn.recv(length, socket.MSG_WAITALL)
            conn.sendall(b"stream: Eicar.Test FOUND\0" if self.marker in body else b"stream: OK\0")
        self.server.close()


def scan_with(settings, content, tmp_path):
    fake = FakeClamd()
    fake.start()
    settings.TCOS_CLAMAV_HOST, settings.TCOS_CLAMAV_PORT = "127.0.0.1", fake.port
    path = tmp_path / "f"
    path.write_bytes(content)
    return scanning.scan_file(path)


def test_the_scanner_client_speaks_the_clamd_protocol(settings, tmp_path):
    assert scan_with(settings, b"just a file", tmp_path) == scanning.CLEAN
    big = os.urandom(300_000)  # several protocol chunks
    assert scan_with(settings, big, tmp_path) == scanning.CLEAN
    assert (
        scan_with(settings, b"x" * 70_000 + b"EICAR-STANDARD-ANTIVIRUS-TEST-FILE", tmp_path)
        == scanning.INFECTED
    )


def test_an_unreachable_scanner_is_an_error_not_a_pass(settings, tmp_path):
    settings.TCOS_CLAMAV_HOST, settings.TCOS_CLAMAV_PORT = "127.0.0.1", 9
    (tmp_path / "f").write_bytes(b"x")
    with pytest.raises(scanning.ScannerError):
        scanning.scan_file(tmp_path / "f")


def clamd_available():
    try:
        socket.create_connection(("127.0.0.1", 3310), timeout=1).close()
        return True
    except OSError:
        return False


@pytest.mark.skipif(not clamd_available(), reason="no real ClamAV daemon on 127.0.0.1:3310")
def test_against_a_real_clamav_daemon(settings, world):  # noqa: F811
    settings.TCOS_CLAMAV_HOST, settings.TCOS_CLAMAV_PORT = "127.0.0.1", 3310
    settings.TCOS_REQUIRE_VIRUS_SCAN = True
    ok = upload(world["rc"], world["request"].pk, content=PDF)
    assert ok.status_code == 201 and ok.json()["scan_status"] == "CLEAN"
    eicar = b"%PDF-1.4\n" + b"X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*"
    bad = upload(world["rc"], world["request"].pk, name="bad.pdf", content=eicar)
    assert bad.status_code == 400
    assert Document.objects.count() == 1  # nothing stored for the infected one
    assert not any(p.suffix == ".part" for p in Path(documents.storage_root()).rglob("*"))
