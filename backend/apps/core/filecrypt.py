"""Encryption at rest for uploaded files (Slice 12).

Each file is stored as a sequence of AES-256-GCM sealed chunks (64 KiB of content each), so a
large file never has to be held in memory and a damaged, shortened, reordered or swapped file
fails to open. The file key is derived (HKDF-SHA-256) from ``TCOS_ENCRYPTION_KEY``; the
storage key of the file is bound into every chunk, so a file copied to another name cannot be
read. Layout: ``b"TCF1"`` + 8 random bytes + chunks. A chunk's nonce is the 8 random bytes plus
its number; its authenticated data is the storage key, the chunk number and a flag marking the
last chunk (which is what makes truncation detectable).

Scope, stated plainly: this protects the files if the disk, a copy of the storage folder or a
backup is stolen without the key. It does not protect against someone who has both the server
and its environment variables. Database and disk encryption are separate production conditions
(docs/ADMIN_SETUP.md).
"""

from __future__ import annotations

import io
import os
import struct
from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from .crypto import _key

MAGIC = b"TCF1"
CHUNK = 64 * 1024
TAG = 16


class FileDamaged(Exception):
    """The stored file cannot be decrypted: damaged, cut short, swapped, or the wrong key."""


def _aead() -> AESGCM:
    derived = HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"tcos-files-v1").derive(
        _key()
    )
    return AESGCM(derived)


def _nonce(prefix: bytes, number: int) -> bytes:
    return prefix + struct.pack(">I", number)


def _aad(storage_key: str, number: int, final: bool) -> bytes:
    return storage_key.encode() + struct.pack(">IB", number, 1 if final else 0)


def encrypt_file(source: Path, destination: Path, storage_key: str) -> None:
    aead = _aead()
    prefix = os.urandom(8)
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with open(source, "rb") as reader, os.fdopen(os.open(destination, flags, 0o600), "wb") as out:
        out.write(MAGIC + prefix)
        number = 0
        block = reader.read(CHUNK)
        while True:
            following = reader.read(CHUNK) if len(block) == CHUNK else b""
            final = not following
            out.write(aead.encrypt(_nonce(prefix, number), block, _aad(storage_key, number, final)))
            if final:
                break
            block, number = following, number + 1


class DecryptingReader(io.RawIOBase):
    """A read-only stream of the original content, decrypted a chunk at a time."""

    def __init__(self, path: Path, storage_key: str):
        self._file = None
        self._file = open(path, "rb")  # noqa: SIM115 - closed in close()
        self._key = storage_key
        self._aead = _aead()
        header = self._file.read(len(MAGIC) + 8)
        if len(header) != len(MAGIC) + 8 or not header.startswith(MAGIC):
            self._file.close()
            raise FileDamaged("not an encrypted file")
        self._prefix = header[len(MAGIC) :]
        self._number = 0
        self._buffer = b""
        self._next = self._file.read(CHUNK + TAG)
        self._done = False

    def readable(self) -> bool:
        return True

    def _fill(self) -> None:
        if self._done:
            return
        sealed = self._next
        self._next = self._file.read(CHUNK + TAG) if len(sealed) == CHUNK + TAG else b""
        final = not self._next
        if len(sealed) < TAG:
            raise FileDamaged("cut short")
        try:
            self._buffer += self._aead.decrypt(
                _nonce(self._prefix, self._number), sealed, _aad(self._key, self._number, final)
            )
        except InvalidTag as exc:
            raise FileDamaged("does not open") from exc
        self._number += 1
        self._done = final

    def readinto(self, target) -> int:
        while not self._buffer and not self._done:
            self._fill()
        count = min(len(target), len(self._buffer))
        target[:count] = self._buffer[:count]
        self._buffer = self._buffer[count:]
        return count

    def close(self) -> None:
        try:
            if self._file is not None:
                self._file.close()
        finally:
            super().close()


def open_decrypted(path: Path, storage_key: str) -> io.BufferedReader:
    return io.BufferedReader(DecryptingReader(path, storage_key), buffer_size=CHUNK)
