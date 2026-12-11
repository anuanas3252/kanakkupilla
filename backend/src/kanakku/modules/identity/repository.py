"""Identity SQL (ARCHITECTURE 6.2): calls to the sign-in functions of migrations 0003
and 0004, and the session queries that run under a principal.

Sign-in runs before any principal exists, so it works through the SECURITY DEFINER
functions `identity.signin_lookup`, `signin_throttle_state`, `record_signin_failure`,
`signin_recovery_codes`, and `open_session`; kanakku_api may execute them and nothing
else on those rows. Every value is a bound parameter with an explicit type (SR-07). No
business rule lives here: the caller decides what to call and when.

After sign-in the unit of work carries a principal, and row-level security scopes
every statement to its owner. The session and credential functions below also name the
owner (and the session or enrolment) in their `WHERE`, so a query still holds if the
policy were ever wrong. They touch only what the role may change: `revoked_at` and
`step_up_at` of a session; the password hash, TOTP secret, last TOTP step and version
of the owner; the owner's recovery codes; and TOTP enrolments.

Lock order. Whatever locks the owner row does so before it locks any session row, as
`identity.open_session` does: `lock_owner` comes first in a credential change, and
`revoke_sessions` takes it itself. No transaction holds a session row lock and then
waits for the owner row, so two of them cannot deadlock. The admin
`revoke_all_sessions_admin` updates session rows without the owner lock; PostgreSQL
resolves a clash as 40P01.

Every function takes the open unit of work of the caller, which owns the transaction.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final, Literal
from uuid import UUID

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.exc import DBAPIError

from kanakku.kernel.ids import new_id
from kanakku.modules.identity import models
from kanakku.modules.identity.errors import (
    CREDENTIALS_CHANGED,
    RECOVERY_CODE_USED,
    TOTP_REPLAY,
    SignInRefused,
)
from kanakku.platform.db.uow import UnitOfWork

type FailureReason = Literal[
    "bad_credentials", "bad_code", "stepup_failed", "throttled"
]

_REFUSALS: Final = frozenset({TOTP_REPLAY, RECOVERY_CODE_USED, CREDENTIALS_CHANGED})

_THROTTLE_STATE: Final = text(
    "SELECT failures, last_failure_at"
    " FROM identity.signin_throttle_state(CAST(:since AS timestamptz))"
)
_SIGNIN_LOOKUP: Final = text(
    "SELECT owner_id, password_hash, totp_secret_ct, totp_last_step, version"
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
    " CAST(:audit_id AS uuid), CAST(:correlation_id AS text),"
    " CAST(:expected_version AS int))"
)


@dataclass(frozen=True, slots=True)
class ThrottleState:
    """Failed attempts since a time, and when the last of them was."""

    failures: int
    last_failure_at: datetime | None


@dataclass(frozen=True, slots=True)
class OwnerCredentials:
    """What sign-in checks for the owner a login names, and the credential `version`
    they belong to (`identity.open_session` refuses another one)."""

    owner_id: UUID
    password_hash: str = field(repr=False)
    totp_secret_ct: bytes = field(repr=False)
    totp_last_step: int
    version: int


@dataclass(frozen=True, slots=True)
class OwnCredentials:
    """What a step-up checks for the signed-in owner: the login (for the failure log),
    the password hash, the sealed TOTP secret, the last TOTP step used, and the
    credential `version` they belong to."""

    login: str
    password_hash: str = field(repr=False)
    totp_secret_ct: bytes = field(repr=False)
    totp_last_step: int
    version: int


@dataclass(frozen=True, slots=True)
class OwnSession:
    """The signed-in session as the session view shows it."""

    login: str
    absolute_expires_at: datetime
    step_up_at: datetime | None


@dataclass(frozen=True, slots=True)
class ListedSession:
    """A live session of the owner. It has no token and no hash."""

    session_id: UUID
    created_at: datetime
    last_seen_at: datetime
    user_agent_class: str


@dataclass(frozen=True, slots=True)
class TotpEnrolment:
    """A TOTP enrolment of the owner: its sealed secret, its expiry, and whether a
    confirm consumed it already."""

    secret_ct: bytes = field(repr=False)
    expires_at: datetime
    consumed: bool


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
    """A new session and its record. Exactly one of the second factors is set.

    `expected_version` is the owner's credential version that sign-in read with the
    credentials it checked.
    """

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
    expected_version: int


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
        version=row.version,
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
    (KP001), the recovery code was burnt already (KP002), or the owner's credential
    version is no longer `expected_version` (KP003). The caller's transaction is then
    failed and must be rolled back. Any other database error propagates.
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
        "expected_version": opening.expected_version,
    }
    try:
        unit.session.execute(_OPEN_SESSION, params)
    except DBAPIError as error:
        if getattr(error.orig, "sqlstate", None) in _REFUSALS:
            raise SignInRefused from None
        raise


# --- Sessions, under a principal ------------------------------------------------------


def _utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC)


def own_session(
    unit: UnitOfWork, *, owner_id: UUID, session_id: UUID
) -> OwnSession | None:
    """The unrevoked session of `owner_id` with its owner's login, or None."""
    sessions, owners = models.sessions, models.owners
    row = unit.session.execute(
        select(owners.c.login, sessions.c.absolute_expires_at, sessions.c.step_up_at)
        .select_from(sessions.join(owners, owners.c.id == sessions.c.owner_id))
        .where(
            sessions.c.id == session_id,
            sessions.c.owner_id == owner_id,
            sessions.c.revoked_at.is_(None),
        )
    ).one_or_none()
    if row is None:
        return None
    step_up_at = row.step_up_at
    return OwnSession(
        login=row.login,
        absolute_expires_at=_utc(row.absolute_expires_at),
        step_up_at=None if step_up_at is None else _utc(step_up_at),
    )


def live_sessions(
    unit: UnitOfWork,
    *,
    owner_id: UUID,
    now: datetime,
    idle: timedelta,
    limit: int,
) -> list[ListedSession]:
    """The owner's sessions that `resolve_session` would still accept at `now`.

    A session is live when it is not revoked, `now` is before its absolute expiry, and
    `now` is before `last_seen_at + idle` (both strict, as `identity.resolve_session`
    has it). Newest `last_seen_at` first, at most `limit`.
    """
    sessions = models.sessions
    result = unit.session.execute(
        select(
            sessions.c.id,
            sessions.c.created_at,
            sessions.c.last_seen_at,
            sessions.c.user_agent_class,
        )
        .where(
            sessions.c.owner_id == owner_id,
            sessions.c.revoked_at.is_(None),
            sessions.c.absolute_expires_at > now,
            sessions.c.last_seen_at > now - idle,
        )
        .order_by(sessions.c.last_seen_at.desc(), sessions.c.id.desc())
        .limit(limit)
    )
    return [
        ListedSession(
            session_id=row.id,
            created_at=_utc(row.created_at),
            last_seen_at=_utc(row.last_seen_at),
            user_agent_class=row.user_agent_class,
        )
        for row in result
    ]


def revoke_session(
    unit: UnitOfWork, *, owner_id: UUID, session_id: UUID, at: datetime
) -> bool:
    """Revoke one session of `owner_id` that is not revoked yet. True if it was."""
    sessions = models.sessions
    result = unit.session.execute(
        update(sessions)
        .where(
            sessions.c.id == session_id,
            sessions.c.owner_id == owner_id,
            sessions.c.revoked_at.is_(None),
        )
        .values(revoked_at=at)
        .returning(sessions.c.id)
    )
    return result.first() is not None


def revoke_sessions(
    unit: UnitOfWork, *, owner_id: UUID, at: datetime, keep: UUID | None
) -> int:
    """Revoke every session of `owner_id` that is not revoked yet, except `keep`.

    A session revoked earlier keeps its time and is not counted. Return the count.
    It locks the owner row first (lock order), so it waits for a sign-in in flight and
    then revokes the session that sign-in opened as well.
    """
    lock_owner(unit, owner_id)
    sessions = models.sessions
    statement = update(sessions).where(
        sessions.c.owner_id == owner_id, sessions.c.revoked_at.is_(None)
    )
    if keep is not None:
        statement = statement.where(sessions.c.id != keep)
    result = unit.session.execute(
        statement.values(revoked_at=at).returning(sessions.c.id)
    )
    return len(result.all())


def own_credentials(unit: UnitOfWork, owner_id: UUID) -> OwnCredentials | None:
    """The credentials of the signed-in owner, for a step-up. No row lock."""
    owners = models.owners
    row = unit.session.execute(
        select(
            owners.c.login,
            owners.c.password_hash,
            owners.c.totp_secret_ct,
            owners.c.totp_last_step,
            owners.c.version,
        ).where(owners.c.id == owner_id)
    ).one_or_none()
    if row is None:
        return None
    return OwnCredentials(
        login=row.login,
        password_hash=row.password_hash,
        totp_secret_ct=bytes(row.totp_secret_ct),
        totp_last_step=row.totp_last_step,
        version=row.version,
    )


def advance_totp_step(
    unit: UnitOfWork, *, owner_id: UUID, step: int, expected_version: int
) -> bool:
    """Use up TOTP step `step`: True only if it is above the last step used and the
    owner's credential version is still `expected_version`.

    The checks and the write are one statement, so two requests with one code cannot
    both win, and a check made with credentials that a change replaced meanwhile
    cannot write. It locks the owner row, which sign-in (`identity.open_session`)
    locks first as well: a command that also changes sessions calls this before it
    does.
    """
    owners = models.owners
    result = unit.session.execute(
        update(owners)
        .where(
            owners.c.id == owner_id,
            owners.c.totp_last_step < step,
            owners.c.version == expected_version,
        )
        .values(totp_last_step=step)
        .returning(owners.c.id)
    )
    return result.first() is not None


def mark_step_up(
    unit: UnitOfWork, *, owner_id: UUID, session_id: UUID, at: datetime
) -> bool:
    """Set `step_up_at` of an unrevoked session of `owner_id`. True if one was set."""
    sessions = models.sessions
    result = unit.session.execute(
        update(sessions)
        .where(
            sessions.c.id == session_id,
            sessions.c.owner_id == owner_id,
            sessions.c.revoked_at.is_(None),
        )
        .values(step_up_at=at)
        .returning(sessions.c.id)
    )
    return result.first() is not None


# --- Credential changes, under a principal --------------------------------------------


def lock_owner(unit: UnitOfWork, owner_id: UUID) -> bool:
    """Lock the owner row (`SELECT ... FOR UPDATE`). True if the owner exists.

    This waits for any sign-in (`identity.open_session`), step-up write or credential
    change of the owner in flight, and holds them off until the caller's transaction
    ends. Take it before any session row (lock order).
    """
    owners = models.owners
    row = unit.session.execute(
        select(owners.c.id).where(owners.c.id == owner_id).with_for_update()
    ).first()
    return row is not None


def lock_live_session(unit: UnitOfWork, *, owner_id: UUID, session_id: UUID) -> bool:
    """Lock the unrevoked session `session_id` of `owner_id`. True if it is one.

    A credential change, revoke-all, and the start of a TOTP enrolment call it after
    `lock_owner`, so a session that a concurrent sign-in or revocation ended cannot go
    on to change a credential, revoke a session, or store an enrolment.
    """
    sessions = models.sessions
    row = unit.session.execute(
        select(sessions.c.id)
        .where(
            sessions.c.id == session_id,
            sessions.c.owner_id == owner_id,
            sessions.c.revoked_at.is_(None),
        )
        .with_for_update()
    ).first()
    return row is not None


def bump_version(unit: UnitOfWork, *, owner_id: UUID) -> int:
    """Increment the owner's credential version and return the new one.

    Every credential change calls it, so a sign-in or step-up that checked the old
    credentials can no longer write: a sign-in that checked the old credentials is
    refused by `identity.open_session` (KP003), and a step-up by the version
    predicate of `advance_totp_step`.
    """
    owners = models.owners
    version: int = unit.session.execute(
        update(owners)
        .where(owners.c.id == owner_id)
        .values(version=owners.c.version + 1)
        .returning(owners.c.version)
    ).scalar_one()
    return version


def set_password_hash(unit: UnitOfWork, *, owner_id: UUID, password_hash: str) -> None:
    """Store the owner's new password hash."""
    owners = models.owners
    unit.session.execute(
        update(owners)
        .where(owners.c.id == owner_id)
        .values(password_hash=password_hash)
    )


def replace_recovery_codes(
    unit: UnitOfWork, *, owner_id: UUID, code_hashes: Sequence[str], at: datetime
) -> None:
    """Delete every recovery code of the owner, used or not, and store `code_hashes`.

    The new rows get ids in the order of `code_hashes`.
    """
    codes = models.recovery_codes
    unit.session.execute(delete(codes).where(codes.c.owner_id == owner_id))
    unit.session.execute(
        insert(codes),
        [
            {
                "id": new_id(),
                "owner_id": owner_id,
                "code_hash": code_hash,
                "created_at": at,
            }
            for code_hash in code_hashes
        ],
    )


def insert_totp_enrolment(
    unit: UnitOfWork,
    *,
    enrolment_id: UUID,
    owner_id: UUID,
    secret_ct: bytes,
    expires_at: datetime,
) -> None:
    """Store a pending enrolment with its sealed secret."""
    unit.session.execute(
        insert(models.totp_enrolments).values(
            id=enrolment_id,
            owner_id=owner_id,
            secret_ct=secret_ct,
            expires_at=expires_at,
        )
    )


def own_totp_enrolment(
    unit: UnitOfWork, *, owner_id: UUID, enrolment_id: UUID
) -> TotpEnrolment | None:
    """The enrolment `enrolment_id` of `owner_id`, or None. No row lock."""
    enrolments = models.totp_enrolments
    row = unit.session.execute(
        select(
            enrolments.c.secret_ct, enrolments.c.expires_at, enrolments.c.consumed_at
        ).where(enrolments.c.id == enrolment_id, enrolments.c.owner_id == owner_id)
    ).one_or_none()
    if row is None:
        return None
    return TotpEnrolment(
        secret_ct=bytes(row.secret_ct),
        expires_at=_utc(row.expires_at),
        consumed=row.consumed_at is not None,
    )


def consume_totp_enrolment(
    unit: UnitOfWork, *, owner_id: UUID, enrolment_id: UUID, at: datetime
) -> bool:
    """Mark the enrolment consumed at `at`: True only if it was still pending.

    Pending means not consumed and `at` before its expiry. The check and the write are
    one statement, so one enrolment confirms at most once.
    """
    enrolments = models.totp_enrolments
    result = unit.session.execute(
        update(enrolments)
        .where(
            enrolments.c.id == enrolment_id,
            enrolments.c.owner_id == owner_id,
            enrolments.c.consumed_at.is_(None),
            enrolments.c.expires_at > at,
        )
        .values(consumed_at=at)
        .returning(enrolments.c.id)
    )
    return result.first() is not None


def set_totp_secret(
    unit: UnitOfWork, *, owner_id: UUID, secret_ct: bytes, step: int
) -> None:
    """Store the owner's new sealed TOTP secret, with `step` as its last used step."""
    owners = models.owners
    unit.session.execute(
        update(owners)
        .where(owners.c.id == owner_id)
        .values(totp_secret_ct=secret_ct, totp_last_step=step)
    )
