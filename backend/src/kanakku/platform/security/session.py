"""Session tokens and session validation (ARCHITECTURE 11.2, SR-01, SR-12).

A session token is `secrets.token_urlsafe(32)`: 256 random bits as exactly 43
characters of unpadded base64url. It lives only in the `__Host-kp_session` cookie. The
database stores only its SHA-256 (`identity.sessions.token_hash`).

`resolve_session` is the one place that turns a token into a `Principal`, through
`Principal._from_session` (SR-01; `tests/architecture/test_principal_minting.py` keeps
it that way). It refuses any value that is not shaped like a token before it opens a
unit of work, so a malformed or oversized cookie costs no database call.

Nothing here logs, and no error message carries a token or its hash.
"""

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from sqlalchemy import text

from kanakku.platform.db.uow import UowFactory
from kanakku.platform.security.principal import Principal

SESSION_COOKIE: Final = "__Host-kp_session"

_TOKEN_BYTES: Final = 32
# 32 bytes of base64url without padding are 43 characters. `fullmatch` with ASCII
# classes refuses anything else, including a trailing newline.
_TOKEN_SHAPE: Final = re.compile(r"[A-Za-z0-9_-]{43}", re.ASCII)
_ONE_SECOND: Final = timedelta(seconds=1)

_RESOLVE: Final = text(
    "SELECT session_id, owner_id, step_up_at"
    " FROM identity.resolve_session(:token_hash, :at, :idle_seconds)"
)


@dataclass(frozen=True, slots=True)
class SessionContext:
    """A valid session: its principal and when its owner last passed step-up."""

    principal: Principal
    step_up_at: datetime | None


def new_session_token() -> str:
    """Return a new session token: 256 random bits, unpadded base64url."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def is_session_token(value: object) -> bool:
    """True if `value` has the exact shape of a session token."""
    return isinstance(value, str) and _TOKEN_SHAPE.fullmatch(value) is not None


def hash_session_token(token: str) -> bytes:
    """Return the SHA-256 of a session token, the value the database stores.

    Raise `ValueError` with a fixed message for anything not shaped like a token.
    """
    if not is_session_token(token):
        message = "not a session token"
        raise ValueError(message)
    return hashlib.sha256(token.encode("ascii")).digest()


def resolve_session(
    uow: UowFactory, token: str, *, now: datetime, idle: timedelta
) -> SessionContext | None:
    """Return the session of `token` at `now`, or None.

    None covers a malformed token, an unknown one, and a revoked, idle, or expired
    session alike, so a caller cannot tell them apart. A found session has its
    `last_seen_at` moved to `now`: `identity.resolve_session` does that, and this
    function commits it. The idle limit is passed in whole seconds.
    """
    if now.utcoffset() is None:
        message = "now must be timezone-aware"
        raise ValueError(message)
    if idle < _ONE_SECOND:
        message = "idle must be at least one second"
        raise ValueError(message)
    if not is_session_token(token):
        return None
    params = {
        "token_hash": hash_session_token(token),
        "at": now,
        "idle_seconds": idle // _ONE_SECOND,
    }
    with uow(None) as unit:
        row = unit.session.execute(_RESOLVE, params).one_or_none()
        unit.commit()
    if row is None:
        return None
    step_up_at = None if row.step_up_at is None else row.step_up_at.astimezone(UTC)
    return SessionContext(
        principal=Principal._from_session(
            owner_id=row.owner_id, session_id=row.session_id
        ),
        step_up_at=step_up_at,
    )
