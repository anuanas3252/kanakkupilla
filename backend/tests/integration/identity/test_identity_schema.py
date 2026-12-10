"""The identity schema and its sign-in functions (Task 15; SR-01, SR-02, SR-07, SR-08,
SR-12; ARCHITECTURE 11.2).

Runtime paths run as kanakku_api through `api_uow` (ruling G5). Sign-in has no
principal yet, so it calls the SECURITY DEFINER functions from a unit of work without
one, as the gate and the sign-in route will. The migrator seeds owners (`seed_owner`)
and reads rows back; it bypasses RLS, so it sees every owner's rows.

The definer functions are owned by the migrator, so they run with RLS off and only
their own checks keep owners apart (Task 10 carry-in). `identity.owners` holds one owner
at most, so the `two_owners` fixture drops that index for one test and restores it
afterwards; each xdist worker has its own database.
"""

import hashlib
import secrets
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg
import pytest
from sqlalchemy import Engine, Row, TextClause, text
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError

from kanakku.kernel.ids import new_id
from kanakku.modules.identity.domain.passwords import verify_password
from kanakku.modules.identity.domain.totp import totp_aad
from kanakku.platform.db.schema import RUNTIME_ROLES
from kanakku.platform.db.uow import UowFactory
from kanakku.platform.security.principal import Principal
from tests.factories.identity import (
    OWNER_PASSWORD,
    RFC_SECRET,
    SeededOwner,
    seed_owner,
)
from tests.factories.principals import principal_for_tests
from tests.integration.harness import MIGRATOR, admin_probe, sqlstate_of

T0 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
TOTP_STEP_SECONDS = 30
IDLE_SECONDS = 30 * 60
ABSOLUTE = timedelta(hours=12)
LOGIN_HASH = hashlib.sha256(b"owner").digest()

OPEN_SESSION = text(
    "SELECT identity.open_session(:session_id, :owner_id, :token_hash, :at,"
    " CAST(:absolute_expires_at AS timestamptz), :totp_step, :recovery_code_id,"
    " :user_agent_class, :attempt_id, :login_hash, :audit_id, :correlation_id,"
    " :expected_version)"
)
RESOLVE = text(
    "SELECT session_id, owner_id, step_up_at"
    " FROM identity.resolve_session(:token_hash, :at, :idle_seconds)"
)
LOOKUP = text(
    "SELECT owner_id, password_hash, totp_secret_ct, totp_last_step, version"
    " FROM identity.signin_lookup(:login)"
)
THROTTLE = text(
    "SELECT failures, last_failure_at"
    " FROM identity.signin_throttle_state(CAST(:since AS timestamptz))"
)
RECORD_FAILURE = text(
    "SELECT identity.record_signin_failure(:attempt_id, :login_hash, :reason, :at,"
    " :audit_id, :correlation_id)"
)
RECOVERY_CODES = text(
    "SELECT code_id, code_hash FROM identity.signin_recovery_codes(:owner_id)"
)

SESSIONS = text(
    "SELECT id, owner_id, token_hash, created_at, last_seen_at, absolute_expires_at,"
    " revoked_at, step_up_at, user_agent_class FROM identity.sessions"
    " ORDER BY created_at, id"
)
ATTEMPTS = text(
    "SELECT id, login_hash, succeeded, reason, at FROM identity.signin_attempts"
    " ORDER BY at, id"
)
AUDIT = text(
    "SELECT id, owner_id, actor, action, object_type, object_id, result,"
    " correlation_id, details FROM audit.events ORDER BY occurred_at, id"
)
CODES = text(
    "SELECT id, owner_id, used_at FROM identity.recovery_codes ORDER BY created_at, id"
)
TOTP_LAST_STEP = text("SELECT totp_last_step FROM identity.owners WHERE id = :id")
SET_VERSION = text("UPDATE identity.owners SET version = :version WHERE id = :id")
# A seeded owner starts at version 1, the column default.
FIRST_VERSION = 1
INSERT_ENROLMENT = text(
    "INSERT INTO identity.totp_enrolments (id, owner_id, secret_ct, expires_at)"
    " VALUES (:id, :owner_id, :secret_ct, :expires_at)"
)
INSERT_ATTEMPT = text(
    "INSERT INTO identity.signin_attempts (id, login_hash, succeeded, reason, at)"
    " VALUES (:id, :login_hash, :succeeded, :reason, :at)"
)
SINGLE_OWNER_INDEX = (
    "CREATE UNIQUE INDEX owners_single_owner ON identity.owners USING btree ((true))"
)

# The owned identity tables, with a count statement for each (no SQL is built at run
# time).
OWNED_COUNTS = {
    "identity.owners": text("SELECT count(*) FROM identity.owners"),
    "identity.recovery_codes": text("SELECT count(*) FROM identity.recovery_codes"),
    "identity.sessions": text("SELECT count(*) FROM identity.sessions"),
    "identity.totp_enrolments": text("SELECT count(*) FROM identity.totp_enrolments"),
}


def _step(at: datetime) -> int:
    return int(at.timestamp()) // TOTP_STEP_SECONDS


def _correlation_id() -> str:
    return str(new_id())


@dataclass(frozen=True, slots=True)
class Opened:
    session_id: UUID
    token: str
    token_hash: bytes
    attempt_id: UUID
    audit_id: UUID


def _open_params(
    owner_id: UUID | None,
    *,
    totp_step: int | None = None,
    recovery_code_id: UUID | None = None,
    at: datetime | None = T0,
    token: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    token = token or secrets.token_urlsafe(32)
    params: dict[str, Any] = {
        "session_id": new_id(),
        "owner_id": owner_id,
        "token": token,
        "token_hash": hashlib.sha256(token.encode("ascii")).digest(),
        "at": at,
        "absolute_expires_at": (at or T0) + ABSOLUTE,
        "totp_step": totp_step,
        "recovery_code_id": recovery_code_id,
        "user_agent_class": "desktop",
        "attempt_id": new_id(),
        "login_hash": LOGIN_HASH,
        "audit_id": new_id(),
        "correlation_id": _correlation_id(),
        "expected_version": FIRST_VERSION,
    }
    params.update(overrides)
    return params


def _open(
    api_uow: UowFactory,
    owner_id: UUID | None,
    *,
    principal: Principal | None = None,
    **arguments: Any,
) -> Opened:
    """Call identity.open_session in its own unit of work and commit."""
    params = _open_params(owner_id, **arguments)
    _run(api_uow, OPEN_SESSION, params, principal=principal)
    return Opened(
        session_id=params["session_id"],
        token=params["token"],
        token_hash=params["token_hash"],
        attempt_id=params["attempt_id"],
        audit_id=params["audit_id"],
    )


def _run(
    api_uow: UowFactory,
    statement: TextClause,
    params: Mapping[str, Any],
    *,
    principal: Principal | None = None,
) -> list[Row[Any]]:
    """Run one query as kanakku_api in its own unit of work, commit, return its rows."""
    with api_uow(principal) as u:
        rows = list(u.session.execute(statement, params))
        u.commit()
    return rows


def _write(
    api_uow: UowFactory,
    statement: TextClause,
    params: Mapping[str, Any],
    *,
    principal: Principal,
) -> None:
    """Run one write that returns no rows as kanakku_api, and commit."""
    with api_uow(principal) as u:
        u.session.execute(statement, params)
        u.commit()


def _resolve(
    api_uow: UowFactory,
    token_hash: bytes,
    at: datetime,
    *,
    principal: Principal | None = None,
) -> list[tuple[Any, ...]]:
    params = {"token_hash": token_hash, "at": at, "idle_seconds": IDLE_SECONDS}
    return [tuple(row) for row in _run(api_uow, RESOLVE, params, principal=principal)]


def _record_params(
    reason: str, *, at: datetime = T0, **overrides: Any
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "attempt_id": new_id(),
        "login_hash": LOGIN_HASH,
        "reason": reason,
        "at": at,
        "audit_id": new_id(),
        "correlation_id": _correlation_id(),
    }
    params.update(overrides)
    return params


def _rows(migrator_engine: Engine, statement: TextClause) -> list[dict[str, Any]]:
    with migrator_engine.connect() as c:
        return [dict(row) for row in c.execute(statement).mappings()]


def _code_ids(api_uow: UowFactory, owner_id: UUID) -> list[UUID]:
    rows = _run(api_uow, RECOVERY_CODES, {"owner_id": owner_id})
    return [row.code_id for row in rows]


def _message(error: pytest.ExceptionInfo[DBAPIError]) -> str:
    orig = error.value.orig
    assert isinstance(orig, psycopg.Error)
    return orig.diag.message_primary or ""


def _assert_fails(
    error: pytest.ExceptionInfo[DBAPIError], sqlstate: str, message: str | None = None
) -> None:
    assert sqlstate_of(error.value) == sqlstate
    if message is not None:
        assert _message(error) == message


@pytest.fixture
def owner(migrator_engine: Engine, sealer) -> SeededOwner:
    return seed_owner(migrator_engine, sealer)


@pytest.fixture
def two_owners(migrator_engine: Engine, sealer) -> Iterator[tuple[SeededOwner, ...]]:
    """Owners A and B. The single-owner index is dropped for the test, then restored."""
    with migrator_engine.begin() as c:
        c.execute(text("DROP INDEX identity.owners_single_owner"))
    try:
        yield (
            seed_owner(migrator_engine, sealer, login="owner_a"),
            seed_owner(migrator_engine, sealer, login="owner_b"),
        )
    finally:
        with migrator_engine.begin() as c:
            c.execute(text("TRUNCATE identity.owners CASCADE"))
            c.execute(text(SINGLE_OWNER_INDEX))


# --- The tables ---------------------------------------------------------------------


def test_single_owner_invariant(migrator_engine, sealer, owner):
    with pytest.raises(IntegrityError) as error:
        seed_owner(migrator_engine, sealer, login="second")
    assert sqlstate_of(error.value) == "23505"
    with migrator_engine.connect() as c:
        definition = c.scalar(
            text(
                "SELECT indexdef FROM pg_catalog.pg_indexes"
                " WHERE schemaname = 'identity' AND indexname = 'owners_single_owner'"
            )
        )
    assert definition == SINGLE_OWNER_INDEX


def test_login_must_be_lowercase(migrator_engine, sealer):
    with pytest.raises(IntegrityError) as error:
        seed_owner(migrator_engine, sealer, login="Owner")
    assert sqlstate_of(error.value) == "23514"


CHECKED_ROWS = {
    "token_hash_too_short": ("sessions", {"token_hash": b"\x01" * 31}),
    "token_hash_too_long": ("sessions", {"token_hash": b"\x01" * 33}),
    "user_agent_class": ("sessions", {"user_agent_class": "tablet"}),
    "attempt_reason": ("attempts", {"reason": "throttled"}),
    "attempt_ok_but_failed": ("attempts", {"reason": "ok", "succeeded": False}),
    "attempt_failed_but_succeeded": ("attempts", {"succeeded": True}),
    "attempt_login_hash": ("attempts", {"login_hash": b"\x01" * 31}),
}
INSERT_SESSION = text(
    "INSERT INTO identity.sessions (id, owner_id, token_hash, created_at, last_seen_at,"
    " absolute_expires_at, user_agent_class) VALUES (:id, :owner_id, :token_hash,"
    " :at, :at, :expires, :user_agent_class)"
)


@pytest.mark.parametrize(("table", "change"), CHECKED_ROWS.values(), ids=CHECKED_ROWS)
def test_table_checks_refuse_bad_rows(migrator_engine, owner, table, change):
    # The migrator writes here because no runtime role may insert these rows at all.
    if table == "sessions":
        statement = INSERT_SESSION
        row = {
            "id": new_id(),
            "owner_id": owner.owner_id,
            "token_hash": b"\x01" * 32,
            "at": T0,
            "expires": T0 + ABSOLUTE,
            "user_agent_class": "desktop",
        }
    else:
        statement = INSERT_ATTEMPT
        row = {
            "id": new_id(),
            "login_hash": LOGIN_HASH,
            "succeeded": False,
            "reason": "bad_code",
            "at": T0,
        }
    with pytest.raises(IntegrityError) as error, migrator_engine.begin() as c:
        c.execute(statement, {**row, **change})
    assert sqlstate_of(error.value) == "23514"


def test_api_role_reads_no_owner_without_principal(api_uow, migrator_engine, owner):
    _open(api_uow, owner.owner_id, totp_step=_step(T0))
    with migrator_engine.begin() as c:
        c.execute(
            INSERT_ENROLMENT,
            {
                "id": new_id(),
                "owner_id": owner.owner_id,
                "secret_ct": b"sealed",
                "expires_at": T0,
            },
        )
    expected = {
        "identity.owners": 1,
        "identity.recovery_codes": 10,
        "identity.sessions": 1,
        "identity.totp_enrolments": 1,
    }
    nobody = dict.fromkeys(expected, 0)
    for principal, counts in [
        (None, nobody),
        (principal_for_tests(new_id()), nobody),
        (principal_for_tests(owner.owner_id), expected),
    ]:
        with api_uow(principal) as u:
            seen = {name: u.session.scalar(q) for name, q in OWNED_COUNTS.items()}
        assert seen == counts


def test_deleting_the_owner_deletes_its_identity_rows(api_uow, migrator_engine, owner):
    _open(api_uow, owner.owner_id, totp_step=_step(T0))
    _run(api_uow, RECORD_FAILURE, _record_params("bad_code"))
    with migrator_engine.begin() as c:
        c.execute(
            INSERT_ENROLMENT,
            {
                "id": new_id(),
                "owner_id": owner.owner_id,
                "secret_ct": b"sealed",
                "expires_at": T0,
            },
        )
        c.execute(
            text("DELETE FROM identity.owners WHERE id = :id"), {"id": owner.owner_id}
        )
        counts = {name: c.scalar(q) for name, q in OWNED_COUNTS.items()}
        attempts = c.scalar(text("SELECT count(*) FROM identity.signin_attempts"))
    assert counts == dict.fromkeys(OWNED_COUNTS, 0)
    # The sign-in log holds no owner, so it stays: one success and one failure.
    assert attempts == 2


# --- Grants -------------------------------------------------------------------------

TABLE_GRANTS = text(
    """
    SELECT c.relname, coalesce(r.rolname, 'PUBLIC'), a.privilege_type
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    CROSS JOIN LATERAL aclexplode(c.relacl) AS a
    LEFT JOIN pg_catalog.pg_roles AS r ON r.oid = a.grantee
    WHERE n.nspname = 'identity' AND c.relkind = 'r' AND a.grantee <> c.relowner
    """
)
COLUMN_GRANTS = text(
    """
    SELECT c.relname, att.attname, coalesce(r.rolname, 'PUBLIC'), a.privilege_type
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    JOIN pg_catalog.pg_attribute AS att ON att.attrelid = c.oid
    CROSS JOIN LATERAL aclexplode(att.attacl) AS a
    LEFT JOIN pg_catalog.pg_roles AS r ON r.oid = a.grantee
    WHERE n.nspname = 'identity' AND att.attacl IS NOT NULL
    """
)
FUNCTION_GRANTS = text(
    """
    SELECT p.proname, coalesce(r.rolname, 'PUBLIC'), a.privilege_type
    FROM pg_catalog.pg_proc AS p
    JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
    CROSS JOIN LATERAL aclexplode(p.proacl) AS a
    LEFT JOIN pg_catalog.pg_roles AS r ON r.oid = a.grantee
    WHERE n.nspname = 'identity' AND a.grantee <> p.proowner
    """
)
FUNCTIONS = text(
    """
    SELECT p.proname, pg_catalog.pg_get_function_identity_arguments(p.oid),
      pg_catalog.pg_get_function_result(p.oid), p.prosecdef, p.proconfig,
      pg_catalog.pg_get_userbyid(p.proowner), p.proisstrict
    FROM pg_catalog.pg_proc AS p
    JOIN pg_catalog.pg_namespace AS n ON n.oid = p.pronamespace
    WHERE n.nspname = 'identity'
    """
)
EXECUTE_PRIVILEGE = text(
    "SELECT has_function_privilege(:role, CAST(:fn AS regprocedure), 'EXECUTE')"
)

API = "kanakku_api"
EXPECTED_TABLE_GRANTS = {
    ("owners", API, "SELECT"),
    ("recovery_codes", API, "SELECT"),
    ("recovery_codes", API, "INSERT"),
    ("recovery_codes", API, "DELETE"),
    ("sessions", API, "SELECT"),
    ("totp_enrolments", API, "SELECT"),
    ("totp_enrolments", API, "INSERT"),
}
EXPECTED_COLUMN_GRANTS = {
    ("owners", "password_hash", API, "UPDATE"),
    ("owners", "totp_secret_ct", API, "UPDATE"),
    ("owners", "totp_last_step", API, "UPDATE"),
    ("owners", "version", API, "UPDATE"),
    ("recovery_codes", "used_at", API, "UPDATE"),
    ("sessions", "revoked_at", API, "UPDATE"),
    ("sessions", "step_up_at", API, "UPDATE"),
    ("totp_enrolments", "consumed_at", API, "UPDATE"),
}
# Name, identity arguments, result: the interface of the M0 plan, word for word.
EXPECTED_FUNCTIONS = {
    (
        "signin_lookup",
        "p_login text",
        "TABLE(owner_id uuid, password_hash text, totp_secret_ct bytea,"
        " totp_last_step bigint, version integer)",
    ),
    (
        "signin_throttle_state",
        "p_since timestamp with time zone",
        "TABLE(failures integer, last_failure_at timestamp with time zone)",
    ),
    (
        "record_signin_failure",
        "p_attempt_id uuid, p_login_hash bytea, p_reason text,"
        " p_at timestamp with time zone, p_audit_id uuid, p_correlation_id text",
        "void",
    ),
    (
        "signin_recovery_codes",
        "p_owner_id uuid",
        "TABLE(code_id uuid, code_hash text)",
    ),
    (
        "open_session",
        "p_session_id uuid, p_owner_id uuid, p_token_hash bytea,"
        " p_at timestamp with time zone,"
        " p_absolute_expires_at timestamp with time zone, p_totp_step bigint,"
        " p_recovery_code_id uuid, p_user_agent_class text, p_attempt_id uuid,"
        " p_login_hash bytea, p_audit_id uuid, p_correlation_id text,"
        " p_expected_version integer",
        "void",
    ),
    (
        "resolve_session",
        "p_token_hash bytea, p_at timestamp with time zone, p_idle_seconds integer",
        "TABLE(session_id uuid, owner_id uuid, step_up_at timestamp with time zone)",
    ),
}


def test_identity_grants_are_exactly_the_planned_ones(migrator_engine):
    with migrator_engine.connect() as c:
        assert {tuple(row) for row in c.execute(TABLE_GRANTS)} == EXPECTED_TABLE_GRANTS
        assert {
            tuple(row) for row in c.execute(COLUMN_GRANTS)
        } == EXPECTED_COLUMN_GRANTS
        assert {tuple(row) for row in c.execute(FUNCTION_GRANTS)} == {
            (name, API, "EXECUTE") for name, _, _ in EXPECTED_FUNCTIONS
        }


def test_definer_functions_match_the_plan(migrator_engine):
    with migrator_engine.connect() as c:
        rows = c.execute(FUNCTIONS).all()
        assert {(name, args, result) for name, args, result, *_ in rows} == (
            EXPECTED_FUNCTIONS
        )
        for _name, _args, _result, definer, config, owner, strict in rows:
            assert definer is True
            assert config == ["search_path=pg_catalog, pg_temp"]
            assert owner == MIGRATOR
            # Not STRICT: a NULL argument must reach the function's own checks and
            # raise, not silently return nothing.
            assert strict is False
        signatures = [
            c.scalar(
                text(
                    "SELECT CAST(p.oid AS regprocedure)::text FROM pg_catalog.pg_proc"
                    " AS p WHERE p.pronamespace = CAST('identity' AS regnamespace)"
                    " AND p.proname = :name"
                ),
                {"name": name},
            )
            for name, _, _ in EXPECTED_FUNCTIONS
        ]
        for role in RUNTIME_ROLES:
            for signature in signatures:
                allowed = c.scalar(EXECUTE_PRIVILEGE, {"role": role, "fn": signature})
                assert allowed is (role == API), (role, signature)


SIGNIN_ATTEMPT_STATEMENTS = {
    "select": "SELECT count(*) FROM identity.signin_attempts",
    "insert": "INSERT INTO identity.signin_attempts (id, login_hash, succeeded,"
    " reason, at) VALUES (gen_random_uuid(), '\\x00', false, 'bad_code', now())",
    "update": "UPDATE identity.signin_attempts SET succeeded = false",
    "delete": "DELETE FROM identity.signin_attempts",
    "truncate": "TRUNCATE identity.signin_attempts",
}


@pytest.mark.parametrize(
    "statement", SIGNIN_ATTEMPT_STATEMENTS.values(), ids=SIGNIN_ATTEMPT_STATEMENTS
)
def test_api_role_cannot_touch_signin_attempts(api_uow, statement):
    with api_uow(None) as u, pytest.raises(ProgrammingError) as error:
        u.session.execute(text(statement))
    _assert_fails(error, "42501")
    assert "permission denied" in _message(error)


FORBIDDEN_WRITES = {
    "insert_session": "INSERT INTO identity.sessions (id, owner_id, token_hash,"
    " created_at, last_seen_at, absolute_expires_at, user_agent_class) VALUES"
    " (gen_random_uuid(), gen_random_uuid(), '\\x00', now(), now(), now(), 'other')",
    "delete_session": "DELETE FROM identity.sessions",
    "session_owner": "UPDATE identity.sessions SET owner_id = owner_id",
    "session_token": "UPDATE identity.sessions SET token_hash = token_hash",
    "session_last_seen": "UPDATE identity.sessions SET last_seen_at = last_seen_at",
    "session_expiry": "UPDATE identity.sessions"
    " SET absolute_expires_at = absolute_expires_at",
    "insert_owner": "INSERT INTO identity.owners (id, login, password_hash,"
    " totp_secret_ct) VALUES (gen_random_uuid(), 'x', 'x', '\\x00')",
    "delete_owner": "DELETE FROM identity.owners",
    "owner_id": "UPDATE identity.owners SET id = id",
    "owner_login": "UPDATE identity.owners SET login = login",
    "code_hash": "UPDATE identity.recovery_codes SET code_hash = code_hash",
    "code_owner": "UPDATE identity.recovery_codes SET owner_id = owner_id",
    "enrolment_secret": "UPDATE identity.totp_enrolments SET secret_ct = secret_ct",
    "enrolment_expiry": "UPDATE identity.totp_enrolments SET expires_at = expires_at",
    "delete_enrolment": "DELETE FROM identity.totp_enrolments",
}


@pytest.mark.parametrize("statement", FORBIDDEN_WRITES.values(), ids=FORBIDDEN_WRITES)
def test_api_role_writes_only_granted_columns(api_uow, statement):
    # Even for its own owner: the missing grant refuses before RLS is consulted.
    with (
        api_uow(principal_for_tests(new_id())) as u,
        pytest.raises(ProgrammingError) as error,
    ):
        u.session.execute(text(statement))
    _assert_fails(error, "42501")
    assert "permission denied" in _message(error)


# --- signin_lookup ------------------------------------------------------------------


def test_signin_lookup_finds_owner_by_login(api_uow, sealer, owner):
    [row] = _run(api_uow, LOOKUP, {"login": "owner"})
    assert row.owner_id == owner.owner_id
    assert verify_password(row.password_hash, OWNER_PASSWORD)
    secret = sealer.open(row.totp_secret_ct, aad=totp_aad(owner.owner_id))
    assert secret == RFC_SECRET.encode("ascii")
    assert row.totp_last_step == 0
    assert row.version == FIRST_VERSION
    # Every other login is unknown and gives the same empty answer, never an error.
    for login in ["nobody", "Owner", " owner", "owner ", "owner\n", "", "x" * 5000]:
        assert _run(api_uow, LOOKUP, {"login": login}) == [], login


def test_signin_lookup_rejects_null_login(api_uow):
    with pytest.raises(DBAPIError) as error:
        _run(api_uow, LOOKUP, {"login": None})
    _assert_fails(error, "22023", "p_login must not be null")


# --- open_session -------------------------------------------------------------------


def test_open_session_with_totp_records_session_attempt_and_audit(
    api_uow, migrator_engine, owner
):
    step = _step(T0)
    correlation_id = _correlation_id()
    opened = _open(
        api_uow,
        owner.owner_id,
        totp_step=step,
        user_agent_class="mobile",
        correlation_id=correlation_id,
    )
    assert _rows(migrator_engine, SESSIONS) == [
        {
            "id": opened.session_id,
            "owner_id": owner.owner_id,
            "token_hash": opened.token_hash,
            "created_at": T0,
            "last_seen_at": T0,
            "absolute_expires_at": T0 + ABSOLUTE,
            "revoked_at": None,
            "step_up_at": None,
            "user_agent_class": "mobile",
        }
    ]
    assert _rows(migrator_engine, ATTEMPTS) == [
        {
            "id": opened.attempt_id,
            "login_hash": LOGIN_HASH,
            "succeeded": True,
            "reason": "ok",
            "at": T0,
        }
    ]
    assert _rows(migrator_engine, AUDIT) == [
        {
            "id": opened.audit_id,
            "owner_id": owner.owner_id,
            "actor": "owner",
            "action": "auth.signin",
            "object_type": "identity.session",
            "object_id": opened.session_id,
            "result": "success",
            "correlation_id": correlation_id,
            "details": {"method": "totp"},
        }
    ]
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": owner.owner_id}) == step


def test_open_session_rejects_totp_replay(api_uow, migrator_engine, owner):
    step = _step(T0)
    _open(api_uow, owner.owner_id, totp_step=step)
    for replay in (step, step - 1):
        with pytest.raises(DBAPIError) as error:
            _open(api_uow, owner.owner_id, totp_step=replay)
        _assert_fails(error, "KP001", "totp_replay")
    _open(api_uow, owner.owner_id, totp_step=step + 1)
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": owner.owner_id}) == step + 1
    # The refused calls wrote nothing.
    assert len(_rows(migrator_engine, SESSIONS)) == 2
    assert len(_rows(migrator_engine, ATTEMPTS)) == 2
    assert len(_rows(migrator_engine, AUDIT)) == 2


def test_open_session_with_recovery_code_burns_it_and_revokes_others(
    api_uow, migrator_engine, owner
):
    earlier = [
        _open(api_uow, owner.owner_id, totp_step=_step(T0) + offset)
        for offset in (0, 1)
    ]
    code_ids = _code_ids(api_uow, owner.owner_id)
    assert len(code_ids) == 10
    burnt = code_ids[3]
    later = T0 + timedelta(minutes=5)
    recovered = _open(api_uow, owner.owner_id, recovery_code_id=burnt, at=later)

    used = {row["id"]: row["used_at"] for row in _rows(migrator_engine, CODES)}
    assert used == {code_id: (later if code_id == burnt else None) for code_id in used}
    assert _code_ids(api_uow, owner.owner_id) == [c for c in code_ids if c != burnt]
    revoked = {row["id"]: row["revoked_at"] for row in _rows(migrator_engine, SESSIONS)}
    assert revoked == {
        earlier[0].session_id: later,
        earlier[1].session_id: later,
        recovered.session_id: None,
    }
    for session in earlier:
        assert _resolve(api_uow, session.token_hash, later) == []
    assert _resolve(api_uow, recovered.token_hash, later) == [
        (recovered.session_id, owner.owner_id, None)
    ]
    [*_, audit] = _rows(migrator_engine, AUDIT)
    assert (audit["action"], audit["details"]) == (
        "auth.signin",
        {"method": "recovery_code"},
    )
    # A used code cannot open a second session, and the refusal revokes nothing.
    with pytest.raises(DBAPIError) as error:
        _open(api_uow, owner.owner_id, recovery_code_id=burnt, at=later)
    _assert_fails(error, "KP002", "recovery_code_used")
    assert _resolve(api_uow, recovered.token_hash, later) == [
        (recovered.session_id, owner.owner_id, None)
    ]
    assert len(_rows(migrator_engine, SESSIONS)) == 3


def test_open_session_requires_exactly_one_factor(api_uow, migrator_engine, owner):
    [code_id, *_] = _code_ids(api_uow, owner.owner_id)
    neither: dict[str, Any] = {}
    both: dict[str, Any] = {"totp_step": _step(T0), "recovery_code_id": code_id}
    for factors in [neither, both]:
        with pytest.raises(DBAPIError) as error:
            _open(api_uow, owner.owner_id, **factors)
        _assert_fails(
            error,
            "22023",
            "exactly one of p_totp_step and p_recovery_code_id must be set",
        )
    assert _rows(migrator_engine, SESSIONS) == []
    assert all(row["used_at"] is None for row in _rows(migrator_engine, CODES))
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": owner.owner_id}) == 0


def test_failed_session_insert_undoes_the_factor(api_uow, migrator_engine, owner):
    # The session insert comes last. When it fails (here: a token hash that is already
    # in use), the burnt code, the revocation and the TOTP step roll back with it.
    step = _step(T0)
    existing = _open(api_uow, owner.owner_id, totp_step=step)
    [code_id, *_] = _code_ids(api_uow, owner.owner_id)
    factors: list[dict[str, Any]] = [
        {"recovery_code_id": code_id},
        {"totp_step": step + 1},
    ]
    for factor in factors:
        with pytest.raises(IntegrityError) as error:
            _open(
                api_uow,
                owner.owner_id,
                token_hash=existing.token_hash,
                at=T0 + timedelta(minutes=1),
                **factor,
            )
        assert sqlstate_of(error.value) == "23505"
    assert all(row["used_at"] is None for row in _rows(migrator_engine, CODES))
    [session] = _rows(migrator_engine, SESSIONS)
    assert (session["id"], session["revoked_at"]) == (existing.session_id, None)
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": owner.owner_id}) == step
    assert len(_rows(migrator_engine, ATTEMPTS)) == 1
    assert len(_rows(migrator_engine, AUDIT)) == 1


BAD_OPEN_ARGUMENTS = {
    "session_id_null": ({"session_id": None}, "p_session_id must not be null"),
    "owner_id_null": ({"owner_id": None}, "p_owner_id must not be null"),
    "owner_unknown": ({"owner_id": UUID(int=1)}, "p_owner_id names no owner"),
    "token_hash_null": ({"token_hash": None}, "p_token_hash must be 32 bytes"),
    "token_hash_short": ({"token_hash": b"\x07" * 31}, "p_token_hash must be 32 bytes"),
    "token_hash_long": ({"token_hash": b"\x07" * 33}, "p_token_hash must be 32 bytes"),
    "token_hash_empty": ({"token_hash": b""}, "p_token_hash must be 32 bytes"),
    "at_null": ({"at": None}, "p_at must be a finite time"),
    "expiry_null": (
        {"absolute_expires_at": None},
        "p_absolute_expires_at must be a finite time after p_at",
    ),
    "expiry_infinite": (
        {"absolute_expires_at": "infinity"},
        "p_absolute_expires_at must be a finite time after p_at",
    ),
    "expiry_now": (
        {"absolute_expires_at": T0},
        "p_absolute_expires_at must be a finite time after p_at",
    ),
    "expiry_past": (
        {"absolute_expires_at": T0 - timedelta(seconds=1)},
        "p_absolute_expires_at must be a finite time after p_at",
    ),
    "totp_step_zero": ({"totp_step": 0}, "p_totp_step must be positive"),
    "totp_step_negative": ({"totp_step": -5}, "p_totp_step must be positive"),
    "user_agent_null": (
        {"user_agent_class": None},
        "p_user_agent_class must be desktop, mobile or other",
    ),
    "user_agent_unknown": (
        {"user_agent_class": "tablet"},
        "p_user_agent_class must be desktop, mobile or other",
    ),
    "user_agent_case": (
        {"user_agent_class": "Desktop"},
        "p_user_agent_class must be desktop, mobile or other",
    ),
    "attempt_id_null": ({"attempt_id": None}, "p_attempt_id must not be null"),
    "login_hash_null": ({"login_hash": None}, "p_login_hash must be 32 bytes"),
    "login_hash_short": ({"login_hash": b"\x07" * 31}, "p_login_hash must be 32 bytes"),
    "audit_id_null": ({"audit_id": None}, "p_audit_id must not be null"),
    "correlation_null": (
        {"correlation_id": None},
        "p_correlation_id must be a correlation ID",
    ),
    "correlation_text": (
        {"correlation_id": "not a correlation id"},
        "p_correlation_id must be a correlation ID",
    ),
    "correlation_newline": (
        {"correlation_id": "0" * 36 + "\n"},
        "p_correlation_id must be a correlation ID",
    ),
    "expected_version_null": (
        {"expected_version": None},
        "p_expected_version must be a positive version",
    ),
    "expected_version_zero": (
        {"expected_version": 0},
        "p_expected_version must be a positive version",
    ),
    "expected_version_negative": (
        {"expected_version": -1},
        "p_expected_version must be a positive version",
    ),
}


@pytest.mark.parametrize(
    ("change", "message"), BAD_OPEN_ARGUMENTS.values(), ids=BAD_OPEN_ARGUMENTS
)
def test_open_session_validates_every_argument(
    api_uow, migrator_engine, owner, change, message
):
    factor: dict[str, Any] = {} if "totp_step" in change else {"totp_step": _step(T0)}
    params = {**_open_params(owner.owner_id, **factor), **change}
    with pytest.raises(DBAPIError) as error:
        _run(api_uow, OPEN_SESSION, params)
    # The message names the argument and never carries its value.
    _assert_fails(error, "22023", message)
    assert _rows(migrator_engine, SESSIONS) == []
    assert _rows(migrator_engine, AUDIT) == []
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": owner.owner_id}) == 0


@pytest.mark.parametrize("factor", ["totp", "recovery_code"])
def test_concurrent_sign_ins_with_one_factor_open_one_session(
    api_uow, migrator_engine, owner, factor
):
    """Two sign-ins race with the same TOTP step or recovery code: one wins.

    The first holds its transaction open after open_session. The second must wait for
    it, then see its result and refuse, so the check and the write are one atomic step.
    """
    if factor == "totp":
        arguments: dict[str, Any] = {"totp_step": _step(T0)}
        refusal = "KP001"
    else:
        arguments = {"recovery_code_id": _code_ids(api_uow, owner.owner_id)[0]}
        refusal = "KP002"
    second: dict[str, Any] = {}

    def sign_in_again() -> None:
        try:
            with api_uow(None) as u:
                second["pid"] = u.session.scalar(text("SELECT pg_backend_pid()"))
                u.session.execute(
                    OPEN_SESSION, _open_params(owner.owner_id, **arguments)
                )
                u.commit()
        except DBAPIError as error:
            second["error"] = error

    racer = threading.Thread(target=sign_in_again)
    try:
        with api_uow(None) as first:
            first.session.execute(
                OPEN_SESSION, _open_params(owner.owner_id, **arguments)
            )
            racer.start()
            _wait_until_blocked(migrator_engine, second)
            first.commit()
    finally:
        # If the wait fails, leaving the block rolled the first back, so the second
        # can finish too.
        if racer.is_alive():
            racer.join(timeout=30)
    assert not racer.is_alive()
    assert sqlstate_of(second["error"]) == refusal
    assert len(_rows(migrator_engine, SESSIONS)) == 1


BLOCKED = text("SELECT cardinality(pg_blocking_pids(:pid)) > 0")


def _wait_until_blocked(migrator_engine: Engine, second: dict[str, Any]) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        if "error" in second:
            pytest.fail("the second sign-in did not wait for the first")
        pid = second.get("pid")
        if pid is not None:
            with migrator_engine.connect() as c:
                if c.scalar(BLOCKED, {"pid": pid}):
                    return
        time.sleep(0.02)
    pytest.fail("the second sign-in never waited for the first")


# --- The credential version (migration 0004) -----------------------------------------


@pytest.mark.parametrize("factor", ["totp", "recovery_code"])
def test_open_session_refuses_a_changed_credential_version(
    api_uow, migrator_engine, owner, factor
):
    """A sign-in names the owner version it checked; any other version refuses it.

    A credential change bumps the version, so a sign-in that checked the old password
    or TOTP secret cannot open a session once the change committed (KP003).
    """
    earlier = _open(api_uow, owner.owner_id, totp_step=_step(T0))
    version = FIRST_VERSION + 1
    with migrator_engine.begin() as c:
        c.execute(SET_VERSION, {"version": version, "id": owner.owner_id})
    if factor == "totp":
        arguments: dict[str, Any] = {"totp_step": _step(T0) + 1}
    else:
        arguments = {"recovery_code_id": _code_ids(api_uow, owner.owner_id)[0]}
    for stale in (version - 1, version + 1):
        with pytest.raises(DBAPIError) as error:
            _open(api_uow, owner.owner_id, expected_version=stale, **arguments)
        # A fixed message: it never names either version.
        _assert_fails(error, "KP003", "credentials_changed")
    # The refusals wrote nothing: no session, no log row, no audit row, no used step,
    # no burnt code, and no revocation of the earlier session.
    [session] = _rows(migrator_engine, SESSIONS)
    assert (session["id"], session["revoked_at"]) == (earlier.session_id, None)
    assert len(_rows(migrator_engine, ATTEMPTS)) == 1
    assert len(_rows(migrator_engine, AUDIT)) == 1
    assert all(row["used_at"] is None for row in _rows(migrator_engine, CODES))
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": owner.owner_id}) == _step(T0)
    # The version the owner has now opens the session.
    opened = _open(api_uow, owner.owner_id, expected_version=version, **arguments)
    assert opened.session_id in {row["id"] for row in _rows(migrator_engine, SESSIONS)}


def test_open_session_checks_the_version_after_the_owner_lock(
    api_uow, migrator_engine, owner
):
    """A credential change that holds the owner row when the sign-in arrives wins.

    The sign-in waits on the owner lock, then reads the version the change committed
    and refuses (KP003). A version read before the lock would still see the old one.
    """
    second: dict[str, Any] = {}

    def sign_in_meanwhile() -> None:
        try:
            with api_uow(None) as u:
                second["pid"] = u.session.scalar(text("SELECT pg_backend_pid()"))
                u.session.execute(
                    OPEN_SESSION, _open_params(owner.owner_id, totp_step=_step(T0))
                )
                u.commit()
        except DBAPIError as error:
            second["error"] = error

    racer = threading.Thread(target=sign_in_meanwhile)
    try:
        with api_uow(principal_for_tests(owner.owner_id)) as change:
            change.session.execute(
                text("UPDATE identity.owners SET version = version + 1 WHERE id = :id"),
                {"id": owner.owner_id},
            )
            racer.start()
            _wait_until_blocked(migrator_engine, second)
            change.commit()
    finally:
        if racer.is_alive():
            racer.join(timeout=30)
    assert not racer.is_alive()
    assert sqlstate_of(second["error"]) == "KP003"
    assert _rows(migrator_engine, SESSIONS) == []
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": owner.owner_id}) == 0


# --- Owner scope (definer functions run with RLS off) --------------------------------


def test_definer_functions_refuse_another_owners_scope(api_uow, migrator_engine, owner):
    opened = _open(api_uow, owner.owner_id, totp_step=_step(T0))
    stranger = principal_for_tests(new_id())
    [code_id, *_] = _code_ids(api_uow, owner.owner_id)
    refused: list[tuple[TextClause, dict[str, Any]]] = [
        (RECOVERY_CODES, {"owner_id": owner.owner_id}),
        (OPEN_SESSION, _open_params(owner.owner_id, totp_step=_step(T0) + 1)),
        (OPEN_SESSION, _open_params(owner.owner_id, recovery_code_id=code_id)),
        (RECORD_FAILURE, _record_params("stepup_failed")),
    ]
    for statement, params in refused:
        with pytest.raises(ProgrammingError) as error:
            _run(api_uow, statement, params, principal=stranger)
        _assert_fails(error, "42501", "owner scope mismatch")
    # Functions without an owner argument show the stranger nothing.
    assert _run(api_uow, LOOKUP, {"login": "owner"}, principal=stranger) == []
    later = T0 + timedelta(minutes=1)
    assert _resolve(api_uow, opened.token_hash, later, principal=stranger) == []
    # Nothing changed: no new session, no burnt code, no touch, no record.
    [session] = _rows(migrator_engine, SESSIONS)
    assert (session["last_seen_at"], session["revoked_at"]) == (T0, None)
    assert all(row["used_at"] is None for row in _rows(migrator_engine, CODES))
    assert len(_rows(migrator_engine, ATTEMPTS)) == 1
    assert len(_rows(migrator_engine, AUDIT)) == 1
    # The owner's own scope works.
    mine = principal_for_tests(owner.owner_id, opened.session_id)
    assert len(_run(api_uow, LOOKUP, {"login": "owner"}, principal=mine)) == 1
    assert len(_code_ids_as(api_uow, owner.owner_id, mine)) == 10
    assert _resolve(api_uow, opened.token_hash, later, principal=mine) == [
        (opened.session_id, owner.owner_id, None)
    ]
    _run(api_uow, RECORD_FAILURE, _record_params("stepup_failed"), principal=mine)
    [*_, audit] = _rows(migrator_engine, AUDIT)
    assert (audit["owner_id"], audit["action"]) == (owner.owner_id, "auth.step_up")


def _code_ids_as(
    api_uow: UowFactory, owner_id: UUID, principal: Principal
) -> list[UUID]:
    rows = _run(api_uow, RECOVERY_CODES, {"owner_id": owner_id}, principal=principal)
    return [row.code_id for row in rows]


def test_recovery_code_of_another_owner_opens_nothing(
    api_uow, migrator_engine, two_owners
):
    a, b = two_owners
    a_session = _open(api_uow, a.owner_id, totp_step=_step(T0))
    b_session = _open(api_uow, b.owner_id, totp_step=_step(T0))
    b_code = _code_ids(api_uow, b.owner_id)[0]
    with pytest.raises(DBAPIError) as error:
        _open(api_uow, a.owner_id, recovery_code_id=b_code)
    _assert_fails(error, "KP002", "recovery_code_used")
    assert all(row["used_at"] is None for row in _rows(migrator_engine, CODES))
    # A's own code revokes A's other sessions only.
    later = T0 + timedelta(minutes=1)
    a_code = _code_ids(api_uow, a.owner_id)[0]
    _open(api_uow, a.owner_id, recovery_code_id=a_code, at=later)
    revoked = {row["id"]: row["revoked_at"] for row in _rows(migrator_engine, SESSIONS)}
    assert revoked[a_session.session_id] == later
    assert revoked[b_session.session_id] is None
    codes = _rows(migrator_engine, CODES)
    assert [row["id"] for row in codes if row["used_at"] is not None] == [a_code]


def test_definer_functions_keep_two_owners_apart(api_uow, migrator_engine, two_owners):
    a, b = two_owners
    codes = _rows(migrator_engine, CODES)
    for seeded in (a, b):
        expected = sorted(r["id"] for r in codes if r["owner_id"] == seeded.owner_id)
        assert sorted(_code_ids(api_uow, seeded.owner_id)) == expected
        [row] = _run(api_uow, LOOKUP, {"login": seeded.login})
        assert row.owner_id == seeded.owner_id
    b_session = _open(api_uow, b.owner_id, totp_step=_step(T0))
    as_a = principal_for_tests(a.owner_id)
    assert _resolve(api_uow, b_session.token_hash, T0, principal=as_a) == []
    assert _run(api_uow, LOOKUP, {"login": b.login}, principal=as_a) == []
    with pytest.raises(ProgrammingError) as error:
        _code_ids_as(api_uow, b.owner_id, as_a)
    _assert_fails(error, "42501", "owner scope mismatch")
    # B's TOTP step is B's alone.
    with migrator_engine.connect() as c:
        assert c.scalar(TOTP_LAST_STEP, {"id": a.owner_id}) == 0
        assert c.scalar(TOTP_LAST_STEP, {"id": b.owner_id}) == _step(T0)
    # The API's own writes stay inside the owner's rows (RLS, not the functions).
    with api_uow(as_a) as u:
        touched = u.session.execute(
            text("UPDATE identity.sessions SET revoked_at = :at"), {"at": T0}
        )
        assert touched.rowcount == 0
        u.commit()


def test_record_signin_failure_refuses_to_guess_the_owner(
    api_uow, migrator_engine, two_owners
):
    a, _b = two_owners
    # Without a session there is no single owner to tell, so it writes nothing.
    with pytest.raises(DBAPIError) as error:
        _run(api_uow, RECORD_FAILURE, _record_params("bad_code"))
    _assert_fails(error, "P0003")
    assert _rows(migrator_engine, ATTEMPTS) == []
    assert _rows(migrator_engine, AUDIT) == []
    # Under a session the session's owner is told.
    _run(
        api_uow,
        RECORD_FAILURE,
        _record_params("stepup_failed"),
        principal=principal_for_tests(a.owner_id),
    )
    [audit] = _rows(migrator_engine, AUDIT)
    assert audit["owner_id"] == a.owner_id


# --- resolve_session ----------------------------------------------------------------


def test_resolve_session_idle_and_absolute_expiry(api_uow, migrator_engine, owner):
    idle = _open(api_uow, owner.owner_id, totp_step=_step(T0))
    found = [(idle.session_id, owner.owner_id, None)]
    at = T0
    for _ in range(3):
        at += timedelta(minutes=29)
        assert _resolve(api_uow, idle.token_hash, at) == found
    assert _resolve(api_uow, idle.token_hash, at + timedelta(minutes=31)) == []
    # A refused touch does not move last_seen_at.
    [session] = _rows(migrator_engine, SESSIONS)
    assert session["last_seen_at"] == at

    busy = _open(api_uow, owner.owner_id, totp_step=_step(T0) + 1)
    touches, at = 0, T0
    for _ in range(40):
        if not _resolve(api_uow, busy.token_hash, at + timedelta(minutes=20)):
            break
        touches += 1
        at += timedelta(minutes=20)
    # 20-minute touches keep the session alive until exactly 12 hours, not after.
    assert touches == 35
    assert at + timedelta(minutes=20) == T0 + ABSOLUTE


def test_resolve_session_expiry_boundaries_are_exclusive(api_uow, owner):
    opened = _open(api_uow, owner.owner_id, totp_step=_step(T0))
    found = [(opened.session_id, owner.owner_id, None)]
    idle_end = T0 + timedelta(seconds=IDLE_SECONDS)
    tick = timedelta(microseconds=1)
    assert _resolve(api_uow, opened.token_hash, idle_end) == []
    assert _resolve(api_uow, opened.token_hash, idle_end - tick) == found

    near_end = _open(
        api_uow,
        owner.owner_id,
        totp_step=_step(T0) + 1,
        absolute_expires_at=T0 + timedelta(minutes=10),
    )
    end = T0 + timedelta(minutes=10)
    assert _resolve(api_uow, near_end.token_hash, end) == []
    assert _resolve(api_uow, near_end.token_hash, end - tick) == [
        (near_end.session_id, owner.owner_id, None)
    ]


def test_resolve_session_ignores_revoked(api_uow, migrator_engine, owner):
    opened = _open(api_uow, owner.owner_id, totp_step=_step(T0))
    mine = principal_for_tests(owner.owner_id, opened.session_id)
    step_up_at = T0 + timedelta(minutes=1)
    # The API sets step_up_at and revoked_at itself, under RLS, with its column grants.
    update_step_up = text(
        "UPDATE identity.sessions SET step_up_at = :at WHERE id = :id"
    )
    _write(
        api_uow,
        update_step_up,
        {"at": step_up_at, "id": opened.session_id},
        principal=mine,
    )
    later = T0 + timedelta(minutes=2)
    assert _resolve(api_uow, opened.token_hash, later) == [
        (opened.session_id, owner.owner_id, step_up_at)
    ]
    revoke = text("UPDATE identity.sessions SET revoked_at = :at WHERE id = :id")
    _write(api_uow, revoke, {"at": later, "id": opened.session_id}, principal=mine)
    assert _resolve(api_uow, opened.token_hash, later) == []
    [session] = _rows(migrator_engine, SESSIONS)
    assert session["last_seen_at"] == later


def test_resolve_session_unknown_token_finds_nothing(api_uow):
    assert _resolve(api_uow, secrets.token_bytes(32), T0) == []


BAD_RESOLVE_ARGUMENTS = {
    "token_hash_null": ({"token_hash": None}, "p_token_hash must be 32 bytes"),
    "token_hash_short": ({"token_hash": b"\x07" * 31}, "p_token_hash must be 32 bytes"),
    "token_hash_long": ({"token_hash": b"\x07" * 33}, "p_token_hash must be 32 bytes"),
    "at_null": ({"at": None}, "p_at must be a finite time"),
    "idle_null": ({"idle_seconds": None}, "p_idle_seconds must be positive"),
    "idle_zero": ({"idle_seconds": 0}, "p_idle_seconds must be positive"),
    "idle_negative": ({"idle_seconds": -1}, "p_idle_seconds must be positive"),
}


@pytest.mark.parametrize(
    ("change", "message"), BAD_RESOLVE_ARGUMENTS.values(), ids=BAD_RESOLVE_ARGUMENTS
)
def test_resolve_session_validates_every_argument(api_uow, change, message):
    params = {"token_hash": b"\x07" * 32, "at": T0, "idle_seconds": IDLE_SECONDS}
    with pytest.raises(DBAPIError) as error:
        _run(api_uow, RESOLVE, {**params, **change})
    _assert_fails(error, "22023", message)


# --- signin_recovery_codes ----------------------------------------------------------


def test_signin_recovery_codes_lists_unused_hashes_only(
    api_uow, migrator_engine, owner
):
    rows = _run(api_uow, RECOVERY_CODES, {"owner_id": owner.owner_id})
    assert len(rows) == 10
    assert all(row.code_hash.startswith("$argon2id$") for row in rows)
    with migrator_engine.begin() as c:
        c.execute(
            text("UPDATE identity.recovery_codes SET used_at = :at WHERE id = :id"),
            {"at": T0, "id": rows[0].code_id},
        )
    assert _code_ids(api_uow, owner.owner_id) == [row.code_id for row in rows[1:]]
    assert _code_ids(api_uow, new_id()) == []
    with pytest.raises(DBAPIError) as error:
        _run(api_uow, RECOVERY_CODES, {"owner_id": None})
    _assert_fails(error, "22023", "p_owner_id must not be null")


# --- record_signin_failure and the throttle -----------------------------------------


def test_record_signin_failure_writes_owner_audit(api_uow, migrator_engine, owner):
    expected = [
        ("bad_credentials", "auth.signin"),
        ("bad_code", "auth.signin"),
        ("stepup_failed", "auth.step_up"),
    ]
    calls = []
    for minute, (reason, _action) in enumerate(expected):
        params = _record_params(reason, at=T0 + timedelta(minutes=minute))
        _run(api_uow, RECORD_FAILURE, params)
        calls.append(params)
    assert _rows(migrator_engine, ATTEMPTS) == [
        {
            "id": params["attempt_id"],
            "login_hash": LOGIN_HASH,
            "succeeded": False,
            "reason": params["reason"],
            "at": params["at"],
        }
        for params in calls
    ]
    assert _rows(migrator_engine, AUDIT) == [
        {
            "id": params["audit_id"],
            "owner_id": owner.owner_id,
            "actor": "system",
            "action": action,
            "object_type": None,
            "object_id": None,
            "result": "failure",
            "correlation_id": params["correlation_id"],
            "details": {"reason": reason},
        }
        for params, (reason, action) in zip(calls, expected, strict=True)
    ]


def test_record_signin_failure_without_owner_writes_no_audit(api_uow, migrator_engine):
    # Ruling T15: before any owner exists the failure still counts, but no audit row
    # can be written, and nothing fails.
    params = _record_params("bad_credentials")
    _run(api_uow, RECORD_FAILURE, params)
    [attempt] = _rows(migrator_engine, ATTEMPTS)
    assert (attempt["id"], attempt["reason"]) == (
        params["attempt_id"],
        "bad_credentials",
    )
    assert _rows(migrator_engine, AUDIT) == []


def test_throttled_reason_does_not_count_as_failure(api_uow, migrator_engine, owner):
    params = _record_params("throttled")
    _run(api_uow, RECORD_FAILURE, params)
    assert _rows(migrator_engine, ATTEMPTS) == []
    since = T0 - timedelta(minutes=15)
    assert [tuple(r) for r in _run(api_uow, THROTTLE, {"since": since})] == [(0, None)]
    [audit] = _rows(migrator_engine, AUDIT)
    assert (audit["action"], audit["result"], audit["details"]) == (
        "auth.signin",
        "failure",
        {"reason": "throttled"},
    )
    assert audit["owner_id"] == owner.owner_id


def test_signin_throttle_state_counts_failures_since(api_uow, migrator_engine):
    since = T0 - timedelta(minutes=15)
    for at in [since - timedelta(microseconds=1), since, T0 - timedelta(minutes=1)]:
        _run(api_uow, RECORD_FAILURE, _record_params("bad_credentials", at=at))
    _run(api_uow, RECORD_FAILURE, _record_params("stepup_failed", at=T0))
    # Successes never count, even inside the window.
    with migrator_engine.begin() as c:
        c.execute(
            INSERT_ATTEMPT,
            {
                "id": new_id(),
                "login_hash": LOGIN_HASH,
                "succeeded": True,
                "reason": "ok",
                "at": T0 + timedelta(seconds=1),
            },
        )

    def state(at: datetime | str | None) -> list[tuple[Any, ...]]:
        return [tuple(row) for row in _run(api_uow, THROTTLE, {"since": at})]

    assert state(since) == [(3, T0)]
    assert state(T0 + timedelta(microseconds=1)) == [(0, None)]
    for bad in [None, "-infinity", "infinity"]:
        with pytest.raises(DBAPIError) as error:
            state(bad)
        _assert_fails(error, "22023", "p_since must be a finite time")


BAD_FAILURE_ARGUMENTS = {
    "attempt_id_null": ({"attempt_id": None}, "p_attempt_id must not be null"),
    "login_hash_null": ({"login_hash": None}, "p_login_hash must be 32 bytes"),
    "login_hash_short": ({"login_hash": b"\x07" * 31}, "p_login_hash must be 32 bytes"),
    "reason_null": ({"reason": None}, "p_reason is not a failure reason"),
    "reason_ok": ({"reason": "ok"}, "p_reason is not a failure reason"),
    "reason_unknown": ({"reason": "bad_password"}, "p_reason is not a failure reason"),
    "at_null": ({"at": None}, "p_at must be a finite time"),
    "audit_id_null": ({"audit_id": None}, "p_audit_id must not be null"),
    "correlation_null": (
        {"correlation_id": None},
        "p_correlation_id must be a correlation ID",
    ),
    "correlation_text": (
        {"correlation_id": "x" * 36},
        "p_correlation_id must be a correlation ID",
    ),
}


@pytest.mark.parametrize(
    ("change", "message"), BAD_FAILURE_ARGUMENTS.values(), ids=BAD_FAILURE_ARGUMENTS
)
def test_record_signin_failure_validates_every_argument(
    api_uow, migrator_engine, change, message
):
    params = {**_record_params("bad_code"), **change}
    with pytest.raises(DBAPIError) as error:
        _run(api_uow, RECORD_FAILURE, params)
    _assert_fails(error, "22023", message)
    assert _rows(migrator_engine, ATTEMPTS) == []


# --- search_path and stored secrets -------------------------------------------------

# A schema the caller controls, on the caller's search_path ahead of pg_catalog, with
# an `=` on bytea that is always true and an `octet_length` that always says 32. The
# migrator may use the schema: a definer function skips schemas its owner cannot use.
HIJACK = (
    "CREATE SCHEMA hijack",
    "GRANT USAGE ON SCHEMA hijack TO PUBLIC",
    "CREATE FUNCTION hijack.always(bytea, bytea) RETURNS boolean"
    " LANGUAGE sql AS 'SELECT true'",
    "CREATE OPERATOR hijack.= (LEFTARG = bytea, RIGHTARG = bytea,"
    " FUNCTION = hijack.always)",
    "CREATE FUNCTION hijack.octet_length(bytea) RETURNS integer"
    " LANGUAGE sql AS 'SELECT 32'",
    # The control: a migrator-owned definer function that does not pin search_path.
    "CREATE FUNCTION hijack.unpinned_equal(a bytea, b bytea) RETURNS boolean"
    " LANGUAGE plpgsql SECURITY DEFINER AS 'BEGIN RETURN a = b; END'",
    "ALTER FUNCTION hijack.unpinned_equal(bytea, bytea) OWNER TO kanakku_migrator",
    "SET LOCAL search_path = hijack, public, pg_catalog",
)
UNPINNED_EQUAL = text(
    "SELECT hijack.unpinned_equal(CAST('\\x01' AS bytea), CAST('\\x02' AS bytea))"
)


def test_definer_functions_ignore_the_callers_search_path(
    api_uow, pg_admin_url, worker_db, owner
):
    """A caller's search_path cannot swap the operators or functions the body uses."""
    _open(api_uow, owner.owner_id, totp_step=_step(T0))
    with admin_probe(pg_admin_url, worker_db) as c:
        for statement in HIJACK:
            c.execute(text(statement))
        # The hijack works on the caller's own query and on a definer function that
        # runs as the migrator without its own search_path.
        assert c.scalar(text("SELECT CAST('\\x01' AS bytea) = CAST('\\x02' AS bytea)"))
        assert c.scalar(UNPINNED_EQUAL) is True
        unknown = {"token_hash": secrets.token_bytes(32), "at": T0, "idle_seconds": 60}
        assert c.execute(RESOLVE, unknown).all() == []
        with pytest.raises(DBAPIError) as error:
            c.execute(RESOLVE, {**unknown, "token_hash": b"\x07" * 31})
        _assert_fails(error, "22023", "p_token_hash must be 32 bytes")


# Every row of every table that sign-in writes, as text.
ROW_TEXTS = [
    text("SELECT CAST(t AS text) FROM identity.owners AS t"),
    text("SELECT CAST(t AS text) FROM identity.recovery_codes AS t"),
    text("SELECT CAST(t AS text) FROM identity.sessions AS t"),
    text("SELECT CAST(t AS text) FROM identity.signin_attempts AS t"),
    text("SELECT CAST(t AS text) FROM audit.events AS t"),
]


def test_no_plaintext_secret_is_stored(api_uow, migrator_engine, owner):
    token = secrets.token_urlsafe(32)
    _open(api_uow, owner.owner_id, totp_step=_step(T0), token=token)
    [code_id, *_] = _code_ids(api_uow, owner.owner_id)
    _open(api_uow, owner.owner_id, recovery_code_id=code_id)
    _run(api_uow, RECORD_FAILURE, _record_params("bad_credentials"))
    with migrator_engine.connect() as c:
        dump = "\n".join(
            row for statement in ROW_TEXTS for row in c.scalars(statement)
        ).lower()
    plain = [owner.password, owner.totp_secret, token, *owner.recovery_codes]
    for value in plain:
        assert value.lower() not in dump
        assert value.encode().hex() not in dump
    # The TOTP key itself, as bytes, and the hash of the token in place of the token.
    assert b"12345678901234567890".hex() not in dump
    assert hashlib.sha256(token.encode()).hexdigest() in dump
