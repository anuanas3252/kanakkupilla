"""Identity SQL (ARCHITECTURE 6.2): calls to the sign-in functions of migration 0003.

Sign-in runs before any principal exists, so it works through the SECURITY DEFINER
functions `identity.signin_lookup`, `signin_throttle_state`, `record_signin_failure`,
`signin_recovery_codes`, and `open_session`; kanakku_api may execute them and nothing
else on those rows. Every value is a bound parameter with an explicit type (SR-07). No
business rule lives here: the caller decides what to call and when.

Every function takes the open unit of work of the caller, which owns the transaction.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from kanakku.modules.identity.errors import (
    RECOVERY_CODE_USED,
    TOTP_REPLAY,
    SignInRefused,
)
from kanakku.platform.db.uow import UnitOfWork

type FailureReason = Literal[
    "bad_credentials", "bad_code", "stepup_failed", "throttled"
]

_REFUSALS: Final = frozenset({TOTP_REPLAY, RECOVERY_CODE_USED})

_THROTTLE_STATE: Final = text(
    "SELECT failures, last_failure_at"
    " FROM identity.signin_throttle_state(CAST(:since AS timestamptz))"
)
_SIGNIN_LOOKUP: Final = text(
    "SELECT owner_id, password_hash, totp_secret_ct, totp_last_step"
    " FROM identity.signin_lookup(CAST(:login AS text))"
)
_RECORD_FAILURE: Final = text(
    "SELECT identity.record_signin_failure("
    "CAST(:attempt_id AS uuid), CAST(:login_hash AS bytea), CAST(:reason AS text),"
    " CAST(:at AS timestamptz), CAST(:audit_id AS uuid),"
    " CAST(:correlation_id AS text))"
)
_RECOVERY_CODES: Final = text(
    "SELECT code_id, code_hash"
    " FROM identity.signin_recovery_codes(CAST(:owner_id AS uuid))"
)
_OPEN_SESSION: Final = text(
    "SELECT identity.open_session("
    "CAST(:session_id AS uuid), CAST(:owner_id AS uuid),"
    " CAST(:token_hash AS bytea), CAST(:at AS timestamptz),"
    " CAST(:absolute_expires_at AS timestamptz), CAST(:totp_step AS bigint),"
    " CAST(:recovery_code_id AS uuid), CAST(:user_agent_class AS text),"
    " CAST(:attempt_id AS uuid), CAST(:login_hash AS bytea),"
    " CAST(:audit_id AS uuid), CAST(:correlation_id AS text))"
)


@dataclass(frozen=True, slots=True)
class ThrottleState:
    """Failed attempts since a time, and when the last of them was."""

    failures: int
    last_failure_at: datetime | None


@dataclass(frozen=True, slots=True)
class OwnerCredentials:
    """What sign-in checks for the owner a login names."""

    owner_id: UUID
    password_hash: str = field(repr=False)
    totp_secret_ct: bytes = field(repr=False)
    totp_last_step: int


@dataclass(frozen=True, slots=True)
class SignInFailure:
    """One failed attempt: a sign-in log row (unless throttled) and one audit row."""

    attempt_id: UUID
    login_hash: bytes = field(repr=False)
    reason: FailureReason
    at: datetime
    audit_id: UUID
    correlation_id: str


@dataclass(frozen=True, slots=True)
class SessionOpening:
    """A new session and its record. Exactly one of the second factors is set."""

    session_id: UUID
    owner_id: UUID
    token_hash: bytes = field(repr=False)
    at: datetime
    absolute_expires_at: datetime
    totp_step: int | None
    recovery_code_id: UUID | None
    user_agent_class: str
    attempt_id: UUID
    login_hash: bytes = field(repr=False)
    audit_id: UUID
    correlation_id: str


def throttle_state(unit: UnitOfWork, *, since: datetime) -> ThrottleState:
    """Count the failed attempts at or after `since`, whatever login they named."""
    row = unit.session.execute(_THROTTLE_STATE, {"since": since}).one()
    last = row.last_failure_at
    return ThrottleState(
        failures=row.failures,
        last_failure_at=None if last is None else last.astimezone(UTC),
    )


def signin_lookup(unit: UnitOfWork, login: str) -> OwnerCredentials | None:
    """The credentials of the owner whose login is `login`, or None."""
    row = unit.session.execute(_SIGNIN_LOOKUP, {"login": login}).one_or_none()
    if row is None:
        return None
    return OwnerCredentials(
        owner_id=row.owner_id,
        password_hash=row.password_hash,
        totp_secret_ct=bytes(row.totp_secret_ct),
        totp_last_step=row.totp_last_step,
    )


def record_signin_failure(unit: UnitOfWork, failure: SignInFailure) -> None:
    """Write the failure. A `throttled` one is audited but not counted."""
    unit.session.execute(
        _RECORD_FAILURE,
        {
            "attempt_id": failure.attempt_id,
            "login_hash": failure.login_hash,
            "reason": failure.reason,
            "at": failure.at,
            "audit_id": failure.audit_id,
            "correlation_id": failure.correlation_id,
        },
    )


def signin_recovery_codes(
    unit: UnitOfWork, owner_id: UUID
) -> Sequence[tuple[UUID, str]]:
    """The `(code_id, code_hash)` of the owner's unused recovery codes.

    Call it only after the owner's password matched.
    """
    result = unit.session.execute(_RECOVERY_CODES, {"owner_id": owner_id})
    return [(row.code_id, row.code_hash) for row in result]


def open_session(unit: UnitOfWork, opening: SessionOpening) -> None:
    """Open the session, use up the second factor, and record the success.

    Raise `SignInRefused` when the database refuses: the TOTP step was used already
    (KP001) or the recovery code was burnt already (KP002). The caller's transaction
    is then failed and must be rolled back. Any other database error propagates.
    """
    params = {
        "session_id": opening.session_id,
        "owner_id": opening.owner_id,
        "token_hash": opening.token_hash,
        "at": opening.at,
        "absolute_expires_at": opening.absolute_expires_at,
        "totp_step": opening.totp_step,
        "recovery_code_id": opening.recovery_code_id,
        "user_agent_class": opening.user_agent_class,
        "attempt_id": opening.attempt_id,
        "login_hash": opening.login_hash,
        "audit_id": opening.audit_id,
        "correlation_id": opening.correlation_id,
    }
    try:
        unit.session.execute(_OPEN_SESSION, params)
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) in _REFUSALS:
            raise SignInRefused from None
        raise
