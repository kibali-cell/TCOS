"""Shared result types for applying one device change."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

APPLIED = "APPLIED"
MERGED = "MERGED"
CONFLICT = "CONFLICT"
REJECTED = "REJECTED"
REQUIRES_ONLINE = "REQUIRES_ONLINE"
QUARANTINED = "QUARANTINED"


class Reject(Exception):  # noqa: N818 (reads better as an outcome than as an error)
    """The change is refused. ``message`` is plain language for the person."""

    status = REJECTED

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class RequiresOnline(Reject):
    status = REQUIRES_ONLINE


@dataclass
class ApplyContext:
    user: Any
    device: Any  # None for a resolution made from a signed-in browser
    entity_id: Any
    operation: str
    base_version: int | None
    changed_fields: dict
    client_created_at: Any = None
    instance: Any = None  # the live record, locked, for UPDATE and ARCHIVE


@dataclass
class Outcome:
    status: str
    version: int | None = None
    reason_code: str = ""
    reason: str = ""
    conflict_id: str | None = None
    extra: dict = field(default_factory=dict)
