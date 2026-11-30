"""The sync policy registry (HYBRID_ARCHITECTURE section 4).

Each record type a device may read or change is declared here, in code, so what is offline
is reviewed and tested rather than configured by accident. A model that is not registered is
online-only. ``tests/test_sync_registry.py`` fails if a model has no policy, or if a model's
own ``SYNC_POLICY`` disagrees with what is registered.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

FIELD_MERGE = "FIELD_MERGE"
SERVER_WINS_MANUAL = "SERVER_WINS_MANUAL"


@dataclass(frozen=True)
class Policy:
    entity_type: str  # model label, e.g. "organisation.Department"
    model: Any
    classification: str
    offline_read: bool
    conflict: str
    scope: Callable[[Any], Any]  # user -> queryset of records the user may receive now
    serialize: Callable[[Any], dict]
    # Operations a device may send for this type. Empty = read only.
    operations: frozenset = frozenset()
    # Called as apply(ctx); see push.ApplyContext. None when read only.
    apply: Callable | None = None
    # Whether a change to this object belongs in the log at all.
    loggable: Callable[[Any], bool] = lambda obj: True
    # Matches archived records: they are not held on devices, and are sent as tombstones.
    archived_q: Any = None
    department_of: Callable[[Any], Any] = lambda obj: None
    # Fields a field-level merge may combine. Only meaningful for FIELD_MERGE.
    mergeable_fields: frozenset = field(default_factory=frozenset)
    # True when the record already is what the change asks for (e.g. already read): the
    # change is then harmless to repeat and is reported as merged, not as a conflict.
    satisfied: Callable[[Any, dict], bool] = lambda obj, fields: False

    @property
    def offline_write(self) -> bool:
        return bool(self.operations)


_POLICIES: dict[str, Policy] = {}


def register(policy: Policy) -> None:
    _POLICIES[policy.entity_type] = policy


def unregister(entity_type: str) -> None:
    _POLICIES.pop(entity_type, None)


def get(entity_type: str) -> Policy | None:
    return _POLICIES.get(entity_type)


def all_policies() -> list[Policy]:
    return list(_POLICIES.values())


def for_model(model) -> Policy | None:
    return _POLICIES.get(model._meta.label)
