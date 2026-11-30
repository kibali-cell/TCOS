"""Fresh online re-authentication (Slice 11, D-H4).

A person who is about to make a high-risk decision confirms it is them with their password or a
current authenticator code. The time is kept on the server-side session, so it cannot be
claimed by a client and ends with the session. It is never offered from a queued offline
change: it needs a live request to the server.
"""

from __future__ import annotations

import time

from django.conf import settings
from rest_framework.exceptions import ValidationError

from apps.audit import events as audit_events
from apps.audit.service import record as audit

from . import twofactor

SESSION_KEY = "reauth_at"


def window_seconds() -> int:
    return int(settings.TCOS_REAUTH_MINUTES) * 60


def is_fresh(session) -> bool:
    at = session.get(SESSION_KEY)
    return isinstance(at, (int, float)) and 0 <= time.time() - at <= window_seconds()


def confirm(user, session, password: str = "", code: str = "") -> dict:
    ok = bool(password) and user.check_password(password)
    if not ok and code:
        ok = twofactor.check_code(user, code)
    if not ok:
        audit(
            audit_events.REAUTH_FAILED,
            actor=user,
            success=False,
            object_type="accounts.User",
            object_id=user.pk,
        )
        raise ValidationError({"password": ["That did not match. Try again."]})
    session[SESSION_KEY] = time.time()
    audit(
        audit_events.REAUTH_CONFIRMED,
        actor=user,
        object_type="accounts.User",
        object_id=user.pk,
        metadata={"valid_minutes": settings.TCOS_REAUTH_MINUTES},
    )
    return {"valid_for_seconds": window_seconds()}
