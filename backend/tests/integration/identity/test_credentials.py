"""Credential changes through the real app, as kanakku_api (Task 20; ACC-02, SEC-04,
SEC-05, SEC-07; SR-02, SR-11, SR-12, SR-20, SR-32).

`api_client` is the app that uvicorn runs, built by `build_app` on this worker's
database. Time comes only from the `clock` fixture, never from sleeps. The tests read
what the routes wrote as the migrator (ruling G5), never through the code under test.

A TOTP step can be used once, by sign-in and step-up alike, so a test that steps up
after signing in moves the clock one step first. A new TOTP secret has its own steps:
confirming it does not compare with the step the old secret last used, and the next
sign-in with it needs a code from a later step than the confirm used.

The race tests call the commands directly, with the app's `IdentityDeps`, from threads;
they hold a transaction open at a chosen point and wait until PostgreSQL shows the other
side blocked (`pg_blocking_pids`), so the interleaving is deterministic.
"""

import contextvars
import dataclasses
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

import pyotp
import pytest
from httpx2 import Response
from sqlalchemy import Engine, text
from starlette.testclient import TestClient

from kanakku.kernel.clock import FixedClock
from kanakku.kernel.errors import Unauthenticated
from kanakku.kernel.ids import new_id
from kanakku.modules.identity import commands, repository
from kanakku.modules.identity.deps import IdentityDeps
from kanakku.modules.identity.domain.login import login_fingerprint
from kanakku.modules.identity.domain.passwords import verify_password
from kanakku.modules.identity.domain.recovery import verify_recovery_code
from kanakku.modules.identity.domain.totp import (
    TOTP_ENROLMENT_TTL,
    provisioning_uri,
    totp_aad,
    totp_enrolment_aad,
)
from kanakku.modules.identity.errors import SignInRefused
from kanakku.modules.identity.public.schemas import (
    PasswordChangeRequest,
    TotpConfirmRequest,
)
from kanakku.modules.identity.repository import SessionOpening
from kanakku.platform.db.uow import UowFactory
from kanakku.platform.security.crypto import DecryptionFailed, Sealer, derive_key
from kanakku.platform.security.principal import Principal
from kanakku.platform.security.session import (
    SESSION_COOKIE,
    hash_session_token,
    new_session_token,
)
from tests.factories.identity import SeededOwner, seed_owner
from tests.factories.principals import principal_for_tests
from tests.integration.api_clients import (
    SIGN_IN,
    TEST_APP_KEY,
    SignedIn,
    open_api_client,
)
from tests.integration.harness import give_up_on_locks

PASSWORD = "/api/v1/auth/password"
RECOVERY_CODES = "/api/v1/auth/recovery-codes"
ENROLMENTS = "/api/v1/auth/totp/enrolments"
STEP_UP = "/api/v1/auth/step-up"
SESSION = "/api/v1/auth/session"

FINGERPRINT_KEY = derive_key(TEST_APP_KEY, b"login-fingerprint")
TOTP_STEP = timedelta(seconds=30)
STEP_UP_WINDOW = timedelta(minutes=5)
TICK = timedelta(microseconds=1)
RECOVERY_CODE = re.compile(r"[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}")
BASE32_SECRET = re.compile(r"[A-Z2-7]{32}")
WAIT_S = 10

SIGN_IN_FAILED = {
    "type": "/problems/unauthenticated",
    "title": "Authentication required",
    "status": 401,
    "code": "unauthenticated",
    "detail": "Sign-in failed.",
}

OWNER_ROW = text(
    "SELECT password_hash, totp_secret_ct, totp_last_step, version"
    " FROM identity.owners WHERE id = :id"
)
SESSION_ROWS = text(
    "SELECT id, owner_id, revoked_at FROM identity.sessions ORDER BY id"
)
CODE_ROWS = text(
    "SELECT id, owner_id, code_hash, used_at, created_at"
    " FROM identity.recovery_codes WHERE owner_id = :id ORDER BY id"
)
ENROLMENT_ROWS = text(
    "SELECT id, owner_id, secret_ct, expires_at, consumed_at"
    " FROM identity.totp_enrolments ORDER BY id"
)
ATTEMPT_ROWS = text(
    "SELECT login_hash, succeeded, reason FROM identity.signin_attempts ORDER BY id"
)
AUDIT_ROWS = text(
    "SELECT owner_id, actor, action, object_type, object_id, result, correlation_id,"
    " details FROM audit.events ORDER BY id"
)
SEED_FAILURE = text(
    "INSERT INTO identity.signin_attempts (id, login_hash, succeeded, reason, at)"
    " VALUES (:id, :hash, false, 'bad_code', :at)"
)
BLOCKED = text("SELECT cardinality(pg_blocking_pids(:pid)) > 0")
SINGLE_OWNER_INDEX = (
    "CREATE UNIQUE INDEX owners_single_owner ON identity.owners ((true))"
)
CREDENTIAL_ACTIONS = {
    "auth.password_changed",
    "auth.recovery_codes_regenerated",
    "auth.totp_enrolment_started",
    "auth.totp_reenrolled",
}


# --- Helpers --------------------------------------------------------------------------


def rows(engine: Engine, statement: Any, **params: Any) -> list[Any]:
    with engine.connect() as conn:
        return list(conn.execute(statement, params))


def owner_row(engine: Engine, owner_id: UUID) -> Any:
    [row] = rows(engine, OWNER_ROW, id=owner_id)
    return row


def audit_of(engine: Engine, action: str) -> list[dict[str, Any]]:
    return [row._asdict() for row in rows(engine, AUDIT_ROWS) if row.action == action]


def problem(response: Response) -> dict[str, Any]:
    """The problem body without its correlation ID, which must match the header."""
    assert response.headers["content-type"] == "application/problem+json"
    body: dict[str, Any] = response.json()
    assert body.pop("correlation_id") == response.headers["X-Correlation-ID"]
    return body


def code_at(secret: str, clock: FixedClock, offset: timedelta = timedelta()) -> str:
    """The code of `secret` at the clock's time plus `offset`."""
    return pyotp.TOTP(secret).at(clock.now() + offset)


def wrong_code(secret: str, clock: FixedClock) -> str:
    """A six-digit code that no step in the accepted window of `secret` gives."""
    window = {code_at(secret, clock, offset * TOTP_STEP) for offset in (-1, 0, 1)}
    code = code_at(secret, clock)
    while code in window:
        code = f"{(int(code) + 1) % 1_000_000:06d}"
    return code


def current_step(clock: FixedClock) -> int:
    return int(clock.now().timestamp()) // 30


def confirm_path(enrolment_id: UUID | str) -> str:
    return f"{ENROLMENTS}/{enrolment_id}/confirm"


def sign_in(
    client: TestClient, owner: SeededOwner, clock: FixedClock, **fields: Any
) -> Response:
    """Post a sign-in. By default the owner's login, password, and current TOTP code."""
    body: dict[str, Any] = {"login": owner.login, "password": owner.password}
    if "recovery_code" not in fields:
        body["totp_code"] = code_at(owner.totp_secret, clock)
    body.update(fields)
    return client.post(SIGN_IN, json=body)


def as_session(client: TestClient, owner: SeededOwner, response: Response) -> SignedIn:
    assert response.status_code == 200, response.text
    return SignedIn(
        client=client,
        owner=owner,
        csrf_token=response.json()["csrf_token"],
        session_token=client.cookies[SESSION_COOKIE],
    )


def step_up(session: SignedIn, clock: FixedClock) -> None:
    """Move to the next TOTP step and pass step-up with the owner's credentials."""
    clock.advance(TOTP_STEP)
    response = session.post(
        STEP_UP,
        json={
            "password": session.owner.password,
            "totp_code": code_at(session.owner.totp_secret, clock),
        },
    )
    assert response.status_code == 204, response.text


def start_enrolment(session: SignedIn) -> tuple[UUID, str]:
    response = session.post(ENROLMENTS)
    assert response.status_code == 201, response.text
    body = response.json()
    return UUID(body["enrolment_id"]), body["secret"]


def session_id_of(engine: Engine, session: SignedIn) -> UUID:
    """The id of the session whose token `session` holds, read as the migrator."""
    token_hash = hash_session_token(session.session_token)
    with engine.connect() as conn:
        found = conn.scalar(
            text("SELECT id FROM identity.sessions WHERE token_hash = :hash"),
            {"hash": token_hash},
        )
    assert isinstance(found, UUID)
    return found


def principal_of(engine: Engine, session: SignedIn) -> Principal:
    return principal_for_tests(session.owner.owner_id, session_id_of(engine, session))


def deps_of(session: SignedIn) -> IdentityDeps:
    deps = session.client.app.state.identity  # type: ignore[attr-defined]
    assert isinstance(deps, IdentityDeps)
    return deps


def assert_no_credential_change(
    engine: Engine, owner: SeededOwner, before: Any, codes: list[Any]
) -> None:
    """The owner's credentials, version and codes are as `before`, and no credential
    change was audited."""
    assert owner_row(engine, owner.owner_id) == before
    assert rows(engine, CODE_ROWS, id=owner.owner_id) == codes
    assert not {row.action for row in rows(engine, AUDIT_ROWS)} & (
        CREDENTIAL_ACTIONS - {"auth.totp_enrolment_started"}
    )


# --- Fixtures -------------------------------------------------------------------------


@pytest.fixture
def stepped_up(signed_in: SignedIn, clock: FixedClock) -> SignedIn:
    """`signed_in` after a step-up one TOTP step after its sign-in."""
    step_up(signed_in, clock)
    return signed_in


@pytest.fixture
def other_session(
    api_settings, signed_in: SignedIn, clock: FixedClock
) -> Iterator[SignedIn]:
    """A second session of the owner, from a client with its own cookie jar, opened
    one TOTP step later."""
    clock.advance(TOTP_STEP)
    with open_api_client(api_settings, clock) as client:
        yield as_session(
            client, signed_in.owner, sign_in(client, signed_in.owner, clock)
        )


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


@pytest.fixture
def logged(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture
) -> Callable[[], str]:
    """Return everything logged so far: the JSON lines and the raw records with args."""

    def read() -> str:
        captured = capsys.readouterr()
        records = "".join(f"{r.getMessage()} {r.args!r}" for r in caplog.records)
        return captured.out + captured.err + records

    return read


# --- Every credential route needs a session, CSRF, and a recent step-up ---------------

CHANGE_NAMES = ["password", "recovery-codes", "totp-enrolment", "totp-confirm"]


def change_request(name: str) -> tuple[str, dict[str, Any] | None]:
    """The path and body of a well-formed request to the credential route `name`."""
    if name == "password":
        return PASSWORD, {"new_password": secrets.token_urlsafe(18)}
    if name == "recovery-codes":
        return RECOVERY_CODES, None
    if name == "totp-enrolment":
        return ENROLMENTS, None
    return confirm_path(new_id()), {"totp_code": "123456"}


@pytest.mark.parametrize("when", ["never", "lapsed"])
@pytest.mark.parametrize("name", CHANGE_NAMES)
def test_credential_changes_require_step_up(
    signed_in, clock, migrator_engine, name, when
):
    owner = signed_in.owner
    if when == "lapsed":
        # A step-up opens a window of exactly five minutes.
        step_up(signed_in, clock)
        clock.advance(STEP_UP_WINDOW)
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)
    path, body = change_request(name)
    response = signed_in.post(path, json=body)
    assert response.status_code == 401
    assert problem(response)["code"] == "step_up_required"
    assert_no_credential_change(migrator_engine, owner, before, codes)
    assert rows(migrator_engine, ENROLMENT_ROWS) == []
    assert signed_in.get(SESSION).status_code == 200


def test_a_recovery_code_session_cannot_pass_step_up(
    api_client, owner, clock, migrator_engine
):
    """A session opened with a recovery code cannot change a credential.

    This is deliberate for now. Step-up takes the password and a TOTP code, never a
    recovery code, so an owner who lost the authenticator can sign in but cannot
    re-enrol TOTP, regenerate the codes, or change the password. Whether an admin
    command may reset the TOTP secret is an open owner decision (ARCHITECTURE 11.2).
    """
    opened = sign_in(api_client, owner, clock, recovery_code=owner.recovery_codes[0])
    session = as_session(api_client, owner, opened)
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)
    # The sign-in burnt exactly one code: the session came from a recovery code.
    assert [row.used_at is not None for row in codes].count(True) == 1

    # Step-up takes no recovery code: not in a field of its own, not as the TOTP code.
    for step_up_body in (
        {"password": owner.password, "recovery_code": owner.recovery_codes[1]},
        {"password": owner.password, "totp_code": owner.recovery_codes[1]},
    ):
        refused = session.post(STEP_UP, json=step_up_body)
        assert refused.status_code == 422
        assert problem(refused)["code"] == "validation_failed"
    assert session.get(SESSION).json()["step_up_valid_until"] is None

    for name in CHANGE_NAMES:
        path, body = change_request(name)
        response = session.post(path, json=body)
        assert response.status_code == 401, name
        assert problem(response)["code"] == "step_up_required"
    # Nothing changed, and the step-up attempts burnt no code.
    assert_no_credential_change(migrator_engine, owner, before, codes)
    assert rows(migrator_engine, ENROLMENT_ROWS) == []
    assert session.get(SESSION).status_code == 200


@pytest.mark.parametrize("name", CHANGE_NAMES)
def test_credential_changes_need_a_session(api_client, owner, name):
    path, body = change_request(name)
    response = api_client.post(path, json=body)
    assert response.status_code == 401
    assert problem(response)["code"] == "unauthenticated"
    forged = {"Cookie": f"{SESSION_COOKIE}={new_session_token()}"}
    assert api_client.post(path, json=body, headers=forged).status_code == 401


@pytest.mark.parametrize("name", CHANGE_NAMES)
def test_credential_changes_need_origin_and_csrf(stepped_up, name):
    path, body = change_request(name)
    no_csrf = stepped_up.client.post(path, json=body)
    assert no_csrf.status_code == 403
    assert problem(no_csrf)["code"] == "csrf_failed"
    wrong_origin = stepped_up.post(
        path, json=body, headers={"Origin": "https://evil.test"}
    )
    assert problem(wrong_origin)["code"] == "origin_mismatch"


# --- Password -------------------------------------------------------------------------


def test_change_password_revokes_others_and_swaps_password(
    stepped_up, other_session, api_settings, clock, migrator_engine
):
    owner = stepped_up.owner
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)
    new_password = secrets.token_urlsafe(18)

    response = stepped_up.post(PASSWORD, json={"new_password": new_password})
    assert response.status_code == 204
    assert response.content == b""

    after = owner_row(migrator_engine, owner.owner_id)
    assert verify_password(after.password_hash, new_password)
    assert not verify_password(after.password_hash, owner.password)
    assert after.version == before.version + 1
    # Only the password changed: the TOTP secret, its step and the codes stay.
    assert (after.totp_secret_ct, after.totp_last_step) == (
        before.totp_secret_ct,
        before.totp_last_step,
    )
    assert rows(migrator_engine, CODE_ROWS, id=owner.owner_id) == codes

    # The other session ends; the one that changed the password goes on.
    revoked = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    assert revoked == {
        session_id_of(migrator_engine, stepped_up): None,
        session_id_of(migrator_engine, other_session): clock.now(),
    }
    assert other_session.get(SESSION).status_code == 401
    assert stepped_up.get(SESSION).status_code == 200

    assert audit_of(migrator_engine, "auth.password_changed") == [
        {
            "owner_id": owner.owner_id,
            "actor": "owner",
            "action": "auth.password_changed",
            "object_type": "identity.owner",
            "object_id": owner.owner_id,
            "result": "success",
            "correlation_id": response.headers["X-Correlation-ID"],
            "details": {"sessions_revoked": 1},
        }
    ]

    # The old password now fails sign-in, and the new one works.
    clock.advance(TOTP_STEP)
    with open_api_client(api_settings, clock) as client:
        old = sign_in(client, owner, clock)
        assert old.status_code == 401
        assert problem(old) == SIGN_IN_FAILED
        changed = dataclasses.replace(owner, password=new_password)
        assert sign_in(client, changed, clock).status_code == 200


PASSWORD_RULES = {
    "too_short": ("x" * 11, ["new_password"], "too_short"),
    "too_long": ("x" * 1025, ["new_password"], "too_long"),
    # 57 characters that NFKC turns into 1,026: the limit applies after NFKC.
    "too_long_after_nfkc": ("ﷺ" * 57, ["new_password"], "too_long"),
    # Over the coarse cap, the schema refuses the body before the command runs.
    "over_the_cap": ("x" * 4097, ["body", "new_password"], "string_too_long"),
}


@pytest.mark.parametrize(
    ("password", "loc", "code"), PASSWORD_RULES.values(), ids=PASSWORD_RULES
)
def test_change_password_validates_length(
    stepped_up, migrator_engine, monkeypatch, *, password, loc, code
):
    hashed: list[str] = []
    monkeypatch.setattr(commands, "hash_password", hashed.append)
    owner = stepped_up.owner
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)

    response = stepped_up.post(PASSWORD, json={"new_password": password})
    assert response.status_code == 422
    [error] = problem(response)["errors"]
    assert (error["loc"], error["code"]) == (loc, code)
    assert password not in response.text
    # Refused before any Argon2 work, and nothing changed.
    assert hashed == []
    assert_no_credential_change(migrator_engine, owner, before, codes)


def test_change_password_accepts_the_shortest_password(stepped_up, migrator_engine):
    response = stepped_up.post(PASSWORD, json={"new_password": "x" * 12})
    assert response.status_code == 204
    after = owner_row(migrator_engine, stepped_up.owner.owner_id)
    assert verify_password(after.password_hash, "x" * 12)


# --- Recovery codes -------------------------------------------------------------------


def test_regenerate_recovery_codes_invalidates_old_codes(
    stepped_up, other_session, api_settings, clock, migrator_engine
):
    owner = stepped_up.owner
    old_rows = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)
    # A used code goes as well.
    with migrator_engine.begin() as conn:
        conn.execute(
            text("UPDATE identity.recovery_codes SET used_at = :at WHERE id = :id"),
            {"at": clock.now(), "id": old_rows[0].id},
        )
    before = owner_row(migrator_engine, owner.owner_id)

    response = stepped_up.post(RECOVERY_CODES)
    assert response.status_code == 200
    # The codes are shown this once: no cache may keep them.
    assert response.headers["cache-control"] == "no-store"
    codes = response.json()["codes"]
    assert response.json() == {"codes": codes}
    assert len(codes) == len(set(codes)) == 10
    assert all(RECOVERY_CODE.fullmatch(code) for code in codes)
    assert not set(codes) & set(owner.recovery_codes)

    stored = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)
    assert len(stored) == 10
    assert not {row.id for row in stored} & {row.id for row in old_rows}
    assert {(row.owner_id, row.used_at, row.created_at) for row in stored} == {
        (owner.owner_id, None, clock.now())
    }
    # Only Argon2 hashes are stored, one for each new code, in the order shown.
    for code, row in zip(codes, stored, strict=True):
        assert row.code_hash.startswith("$argon2id$")
        assert verify_recovery_code(row.code_hash, code)
    assert not any(
        verify_recovery_code(row.code_hash, owner.recovery_codes[1]) for row in stored
    )

    after = owner_row(migrator_engine, owner.owner_id)
    assert after.version == before.version + 1
    assert after.password_hash == before.password_hash
    assert other_session.get(SESSION).status_code == 401
    assert stepped_up.get(SESSION).status_code == 200
    assert audit_of(migrator_engine, "auth.recovery_codes_regenerated") == [
        {
            "owner_id": owner.owner_id,
            "actor": "owner",
            "action": "auth.recovery_codes_regenerated",
            "object_type": "identity.owner",
            "object_id": owner.owner_id,
            "result": "success",
            "correlation_id": response.headers["X-Correlation-ID"],
            "details": {"count": 10, "sessions_revoked": 1},
        }
    ]

    # An old code no longer signs in; a new one does.
    with open_api_client(api_settings, clock) as client:
        old = sign_in(client, owner, clock, recovery_code=owner.recovery_codes[1])
        assert old.status_code == 401
        assert problem(old) == SIGN_IN_FAILED
        new = sign_in(client, owner, clock, recovery_code=codes[3])
        assert new.status_code == 200, new.text


# --- TOTP re-enrolment ----------------------------------------------------------------


def test_totp_reenrolment_confirms_with_new_secret(
    stepped_up, other_session, api_settings, clock, migrator_engine, *, sealer
):
    owner = stepped_up.owner
    before = owner_row(migrator_engine, owner.owner_id)

    started = stepped_up.post(ENROLMENTS)
    assert started.status_code == 201
    # The secret is shown this once: no cache may keep it.
    assert started.headers["cache-control"] == "no-store"
    body = started.json()
    assert set(body) == {"enrolment_id", "secret", "provisioning_uri", "expires_at"}
    enrolment_id, secret = UUID(body["enrolment_id"]), body["secret"]
    assert BASE32_SECRET.fullmatch(secret)
    assert secret != owner.totp_secret
    assert body["provisioning_uri"] == provisioning_uri(secret, owner.login)
    expires_at = clock.now() + TOTP_ENROLMENT_TTL
    assert datetime.fromisoformat(body["expires_at"]) == expires_at

    # Starting changes no credential and ends no session.
    assert owner_row(migrator_engine, owner.owner_id) == before
    assert other_session.get(SESSION).status_code == 200
    [pending] = rows(migrator_engine, ENROLMENT_ROWS)
    assert (pending.id, pending.owner_id, pending.expires_at, pending.consumed_at) == (
        enrolment_id,
        owner.owner_id,
        expires_at,
        None,
    )
    assert sealer.open(
        pending.secret_ct, aad=totp_enrolment_aad(owner.owner_id, enrolment_id)
    ) == secret.encode("ascii")
    assert audit_of(migrator_engine, "auth.totp_enrolment_started") == [
        {
            "owner_id": owner.owner_id,
            "actor": "owner",
            "action": "auth.totp_enrolment_started",
            "object_type": "identity.totp_enrolment",
            "object_id": enrolment_id,
            "result": "success",
            "correlation_id": started.headers["X-Correlation-ID"],
            "details": {},
        }
    ]

    # The other session's sign-in used this very step of the old secret: the new
    # secret has its own steps, so its code for this step is not a replay.
    confirmed = stepped_up.post(
        confirm_path(enrolment_id), json={"totp_code": code_at(secret, clock)}
    )
    assert confirmed.status_code == 204
    assert confirmed.content == b""

    after = owner_row(migrator_engine, owner.owner_id)
    # The secret is sealed again, now with the owner's AAD, and its step is used.
    assert sealer.open(
        after.totp_secret_ct, aad=totp_aad(owner.owner_id)
    ) == secret.encode("ascii")
    assert after.totp_last_step == current_step(clock)
    assert after.version == before.version + 1
    assert after.password_hash == before.password_hash
    [consumed] = rows(migrator_engine, ENROLMENT_ROWS)
    assert consumed.consumed_at == clock.now()
    assert other_session.get(SESSION).status_code == 401
    assert stepped_up.get(SESSION).status_code == 200
    assert audit_of(migrator_engine, "auth.totp_reenrolled") == [
        {
            "owner_id": owner.owner_id,
            "actor": "owner",
            "action": "auth.totp_reenrolled",
            "object_type": "identity.totp_enrolment",
            "object_id": enrolment_id,
            "result": "success",
            "correlation_id": confirmed.headers["X-Correlation-ID"],
            "details": {"sessions_revoked": 1},
        }
    ]

    reenrolled = dataclasses.replace(owner, totp_secret=secret)
    with open_api_client(api_settings, clock) as client:
        # The confirm used this step of the new secret: signing in with it is a replay.
        replay = sign_in(client, reenrolled, clock)
        assert problem(replay) == SIGN_IN_FAILED
        # One step later the old secret fails and the new one signs in.
        clock.advance(TOTP_STEP)
        assert problem(sign_in(client, owner, clock)) == SIGN_IN_FAILED
        assert sign_in(client, reenrolled, clock).status_code == 200

    # The enrolment works once.
    again = stepped_up.post(
        confirm_path(enrolment_id), json={"totp_code": code_at(secret, clock)}
    )
    assert again.status_code == 404
    assert problem(again)["code"] == "not_found"


def test_a_confirm_sets_the_step_it_used_even_below_the_old_one(
    stepped_up, api_settings, clock, migrator_engine
):
    # The step-up used this step of the old secret. The confirm uses the PREVIOUS
    # step of the new secret (inside the window): replay protection belongs to a
    # secret, so the last step used becomes that lower step, not the old one.
    owner = stepped_up.owner
    assert owner_row(migrator_engine, owner.owner_id).totp_last_step == current_step(
        clock
    )
    enrolment_id, secret = start_enrolment(stepped_up)
    previous = code_at(secret, clock, -TOTP_STEP)
    confirmed = stepped_up.post(
        confirm_path(enrolment_id), json={"totp_code": previous}
    )
    assert confirmed.status_code == 204
    after = owner_row(migrator_engine, owner.owner_id)
    assert after.totp_last_step == current_step(clock) - 1

    reenrolled = dataclasses.replace(owner, totp_secret=secret)
    with open_api_client(api_settings, clock) as client:
        # The confirm's code is used up; the new secret's code of this step is not.
        replay = sign_in(client, reenrolled, clock, totp_code=previous)
        assert problem(replay) == SIGN_IN_FAILED
        assert sign_in(client, reenrolled, clock).status_code == 200
    assert owner_row(migrator_engine, owner.owner_id).totp_last_step == current_step(
        clock
    )


def test_totp_enrolment_expires(stepped_up, clock, migrator_engine):
    owner = stepped_up.owner
    enrolment_id, secret = start_enrolment(stepped_up)
    clock.advance(timedelta(minutes=11))
    # The first step-up window lapsed meanwhile.
    step_up(stepped_up, clock)
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)

    response = stepped_up.post(
        confirm_path(enrolment_id), json={"totp_code": code_at(secret, clock)}
    )
    assert response.status_code == 409
    assert problem(response) == {
        "type": "/problems/enrolment_expired",
        "title": "Conflict",
        "status": 409,
        "code": "enrolment_expired",
        "detail": "The TOTP enrolment has expired. Start a new one.",
    }
    assert_no_credential_change(migrator_engine, owner, before, codes)
    [pending] = rows(migrator_engine, ENROLMENT_ROWS)
    assert pending.consumed_at is None
    # Not a failed code: nothing is counted.
    assert all(row.succeeded for row in rows(migrator_engine, ATTEMPT_ROWS))


def test_totp_enrolment_expiry_is_exclusive(stepped_up, clock, migrator_engine):
    # Two enrolments one microsecond apart, confirmed at the first one's expiry: the
    # first has expired, the second has one microsecond left.
    first_id, first_secret = start_enrolment(stepped_up)
    expiry = clock.now() + TOTP_ENROLMENT_TTL
    clock.advance(TICK)
    second_id, second_secret = start_enrolment(stepped_up)
    # A fresh step-up whose window covers the expiry; it moves the clock one step.
    clock.advance(expiry - clock.now() - TOTP_STEP)
    step_up(stepped_up, clock)
    assert clock.now() == expiry

    expired = stepped_up.post(
        confirm_path(first_id), json={"totp_code": code_at(first_secret, clock)}
    )
    assert expired.status_code == 409
    assert problem(expired)["code"] == "enrolment_expired"
    alive = stepped_up.post(
        confirm_path(second_id), json={"totp_code": code_at(second_secret, clock)}
    )
    assert alive.status_code == 204, alive.text
    consumed = {
        row.id: row.consumed_at for row in rows(migrator_engine, ENROLMENT_ROWS)
    }
    assert consumed == {first_id: None, second_id: expiry}


def test_totp_enrolment_unknown_id_is_404(stepped_up, migrator_engine):
    owner = stepped_up.owner
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)
    response = stepped_up.post(confirm_path(new_id()), json={"totp_code": "123456"})
    assert response.status_code == 404
    assert problem(response)["code"] == "not_found"
    assert_no_credential_change(migrator_engine, owner, before, codes)
    malformed = stepped_up.post(confirm_path("not-a-uuid"), json={"totp_code": "1"})
    assert malformed.status_code == 422


def test_a_wrong_confirm_code_is_counted_and_keeps_the_enrolment(
    stepped_up, clock, migrator_engine
):
    owner = stepped_up.owner
    enrolment_id, secret = start_enrolment(stepped_up)
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)

    response = stepped_up.post(
        confirm_path(enrolment_id), json={"totp_code": wrong_code(secret, clock)}
    )
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    # Counted for the shared throttle, like a failed step-up, and audited.
    *_, attempt = rows(migrator_engine, ATTEMPT_ROWS)
    assert attempt._asdict() == {
        "login_hash": login_fingerprint(owner.login, FINGERPRINT_KEY),
        "succeeded": False,
        "reason": "stepup_failed",
    }
    [failure] = [a for a in audit_of(migrator_engine, "auth.step_up") if a["details"]]
    assert (failure["result"], failure["details"]) == (
        "failure",
        {"reason": "stepup_failed"},
    )
    # The enrolment is still pending and nothing changed.
    assert_no_credential_change(migrator_engine, owner, before, codes)
    [pending] = rows(migrator_engine, ENROLMENT_ROWS)
    assert pending.consumed_at is None
    # A code of the owner's current secret is not the new secret's either.
    window = {code_at(secret, clock, offset * TOTP_STEP) for offset in (-1, 0, 1)}
    old_code = code_at(owner.totp_secret, clock)
    if old_code not in window:
        old = stepped_up.post(confirm_path(enrolment_id), json={"totp_code": old_code})
        assert problem(old) == SIGN_IN_FAILED

    # The right code still confirms it.
    right = stepped_up.post(
        confirm_path(enrolment_id), json={"totp_code": code_at(secret, clock)}
    )
    assert right.status_code == 204


def test_confirm_is_throttled_like_step_up(stepped_up, clock, migrator_engine):
    owner = stepped_up.owner
    enrolment_id, secret = start_enrolment(stepped_up)
    with migrator_engine.begin() as conn:
        for _ in range(6):
            conn.execute(
                SEED_FAILURE,
                {"id": new_id(), "hash": b"\x07" * 32, "at": clock.now()},
            )
    response = stepped_up.post(
        confirm_path(enrolment_id), json={"totp_code": code_at(secret, clock)}
    )
    assert response.status_code == 429
    assert response.headers["retry-after"] == "1"
    assert problem(response)["code"] == "rate_limited"
    [throttled] = [
        a for a in audit_of(migrator_engine, "auth.signin") if a["result"] == "failure"
    ]
    assert throttled["details"] == {"reason": "throttled"}
    [pending] = rows(migrator_engine, ENROLMENT_ROWS)
    assert pending.consumed_at is None
    assert owner_row(migrator_engine, owner.owner_id).version == 1


def test_the_sealed_enrolment_secret_opens_only_with_its_own_aad(
    stepped_up, sealer: Sealer, migrator_engine
):
    owner_id = stepped_up.owner.owner_id
    first = start_enrolment(stepped_up)
    second = start_enrolment(stepped_up)
    sealed = {row.id: row.secret_ct for row in rows(migrator_engine, ENROLMENT_ROWS)}
    assert first[1] != second[1]
    for (enrolment_id, secret), (other_id, _) in [(first, second), (second, first)]:
        blob = sealed[enrolment_id]
        assert secret.encode("ascii") not in blob
        aad = totp_enrolment_aad(owner_id, enrolment_id)
        assert sealer.open(blob, aad=aad) == secret.encode("ascii")
        for wrong in (
            totp_aad(owner_id),
            totp_enrolment_aad(owner_id, other_id),
            totp_enrolment_aad(new_id(), enrolment_id),
        ):
            with pytest.raises(DecryptionFailed):
                sealer.open(blob, aad=wrong)


# --- Two owners -----------------------------------------------------------------------


@contextmanager
def two_sessions(
    api_settings, owners: tuple[SeededOwner, ...], clock: FixedClock
) -> Iterator[tuple[SignedIn, SignedIn]]:
    """A stepped-up session for each of two owners, at the same time."""
    with (
        open_api_client(api_settings, clock) as client_a,
        open_api_client(api_settings, clock) as client_b,
    ):
        owner_a, owner_b = owners
        a = as_session(client_a, owner_a, sign_in(client_a, owner_a, clock))
        b = as_session(client_b, owner_b, sign_in(client_b, owner_b, clock))
        step_up(a, clock)
        step_up(b, clock)
        yield a, b


def test_two_owners_cannot_touch_each_others_credentials(
    two_owners, api_settings, clock, migrator_engine
):
    with two_sessions(api_settings, two_owners, clock) as (a, b):
        b_before = owner_row(migrator_engine, b.owner.owner_id)
        b_codes = rows(migrator_engine, CODE_ROWS, id=b.owner.owner_id)
        a_enrolment, a_secret = start_enrolment(a)

        # B cannot see or confirm A's enrolment, even with its code.
        stolen = b.post(
            confirm_path(a_enrolment), json={"totp_code": code_at(a_secret, clock)}
        )
        assert stolen.status_code == 404
        assert problem(stolen)["code"] == "not_found"
        [pending] = rows(migrator_engine, ENROLMENT_ROWS)
        assert pending.consumed_at is None
        assert owner_row(migrator_engine, a.owner.owner_id).version == 1

        # A changes every credential; B's stay as they were.
        changed = a.post(PASSWORD, json={"new_password": secrets.token_urlsafe(18)})
        assert changed.status_code == 204
        assert a.post(RECOVERY_CODES).status_code == 200
        confirmed = a.post(
            confirm_path(a_enrolment), json={"totp_code": code_at(a_secret, clock)}
        )
        assert confirmed.status_code == 204
        assert owner_row(migrator_engine, a.owner.owner_id).version == 4
        assert owner_row(migrator_engine, b.owner.owner_id) == b_before
        assert rows(migrator_engine, CODE_ROWS, id=b.owner.owner_id) == b_codes
        assert b.get(SESSION).status_code == 200
        assert a.get(SESSION).status_code == 200
        b_actions = {
            row.action
            for row in rows(migrator_engine, AUDIT_ROWS)
            if row.owner_id == b.owner.owner_id
        }
        assert not b_actions & CREDENTIAL_ACTIONS


# --- Order: Argon2 before the lock, the owner lock first, a live session --------------


@pytest.mark.parametrize("name", ["password", "recovery-codes"])
def test_a_change_hashes_before_it_locks_the_owner(stepped_up, monkeypatch, name):
    events: list[str] = []
    hasher = "hash_password" if name == "password" else "hash_recovery_code"
    real_hash: Callable[[str], str] = getattr(commands, hasher)
    real_lock = repository.lock_owner

    def spy_hash(value: str) -> str:
        events.append("hash")
        return real_hash(value)

    def spy_lock(unit, owner_id):
        events.append("lock")
        return real_lock(unit, owner_id)

    monkeypatch.setattr(commands, hasher, spy_hash)
    monkeypatch.setattr(repository, "lock_owner", spy_lock)
    path, body = change_request(name)
    response = stepped_up.post(path, json=body)
    assert response.status_code in {200, 204}
    # Every Argon2 hash runs before the owner row is locked, so no lock is held
    # across Argon2.
    hashes = [i for i, event in enumerate(events) if event == "hash"]
    assert hashes
    assert events.index("lock") > max(hashes)


@pytest.mark.parametrize("name", ["password", "recovery-codes", "totp-confirm"])
def test_a_change_from_a_session_revoked_meanwhile_changes_nothing(
    stepped_up, clock, migrator_engine, monkeypatch, name
):
    # Another request revoked the caller's session after the gate let this one in.
    # The change locks the owner, then finds its own session revoked: 401, nothing
    # written.
    owner = stepped_up.owner
    body: dict[str, Any] | None
    if name == "totp-confirm":
        enrolment_id, secret = start_enrolment(stepped_up)
        path, body = confirm_path(enrolment_id), {"totp_code": code_at(secret, clock)}
    else:
        path, body = change_request(name)
    before = owner_row(migrator_engine, owner.owner_id)
    codes = rows(migrator_engine, CODE_ROWS, id=owner.owner_id)
    real_lock = repository.lock_owner

    def lock_then_revoke(unit, owner_id):
        locked = real_lock(unit, owner_id)
        with migrator_engine.begin() as conn:
            give_up_on_locks(conn)
            conn.execute(text("UPDATE identity.sessions SET revoked_at = now()"))
        return locked

    monkeypatch.setattr(repository, "lock_owner", lock_then_revoke)
    response = stepped_up.post(path, json=body)
    assert response.status_code == 401
    assert problem(response)["code"] == "unauthenticated"
    assert_no_credential_change(migrator_engine, owner, before, codes)
    assert all(row.consumed_at is None for row in rows(migrator_engine, ENROLMENT_ROWS))


# --- Races ----------------------------------------------------------------------------


def change_credential(
    name: str, deps: IdentityDeps, principal: Principal, clock: FixedClock
) -> Callable[[], object]:
    """A credential change of `principal`'s owner, as the route would run it.

    TOTP re-enrolment starts its enrolment now and confirms it with the code of the
    previous step when called.
    """
    if name == "password":
        request = PasswordChangeRequest(new_password=secrets.token_urlsafe(18))
        return lambda: commands.change_password(deps, principal, request)
    if name == "recovery-codes":
        return lambda: commands.regenerate_recovery_codes(deps, principal)
    # The command stores the correlation ID it generates in its context. It runs in a
    # copy of the test's context, so the ID does not stay in the worker's main context
    # for the tests after this one. The other changes run inside the sign-in request,
    # on the server's thread, and `confirm` does too.
    start = commands.start_totp_enrolment
    view = contextvars.copy_context().run(start, deps, principal)

    def confirm() -> None:
        code = code_at(view.secret, clock, -TOTP_STEP)
        commands.confirm_totp_enrolment(
            deps, principal, view.enrolment_id, TotpConfirmRequest(totp_code=code)
        )

    return confirm


@pytest.mark.parametrize("name", ["password", "recovery-codes", "totp"])
def test_a_sign_in_that_straddles_a_credential_change_fails(
    signed_in, api_settings, clock, migrator_engine, monkeypatch, *, name
):
    """The sign-in checks the OLD credentials, then the change commits, then the
    sign-in tries to open its session: KP003 refuses it with the generic 401.

    The sign-in uses a fresh TOTP step above the one the re-enrolment used, and no
    recovery code, so only the credential version can refuse it.
    """
    owner = signed_in.owner
    principal = principal_of(migrator_engine, signed_in)
    change = change_credential(name, deps_of(signed_in), principal, clock)
    clock.advance(2 * TOTP_STEP)
    real_open = repository.open_session

    def change_then_open(unit, opening):
        change()
        return real_open(unit, opening)

    monkeypatch.setattr(repository, "open_session", change_then_open)
    with open_api_client(api_settings, clock) as client:
        response = sign_in(client, owner, clock)
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    *_, attempt = rows(migrator_engine, ATTEMPT_ROWS)
    assert (attempt.succeeded, attempt.reason) == (False, "bad_code")
    # No session came of it, and the change stands with the session that made it.
    [session] = rows(migrator_engine, SESSION_ROWS)
    assert (session.id, session.revoked_at) == (principal.session_id, None)
    assert owner_row(migrator_engine, owner.owner_id).version == 2


@dataclasses.dataclass
class Racer:
    """An action run in a thread of its own. `outcome` gets its result or its error,
    and `pid` the database backend of its first lock call."""

    name: str
    action: Callable[[], object]
    outcome: dict[str, Any] = dataclasses.field(default_factory=dict)
    pid: int | None = None
    thread: threading.Thread | None = None

    def start(self) -> None:
        def run() -> None:
            try:
                self.outcome["result"] = self.action()
            except Exception as error:  # noqa: BLE001 - the test inspects it
                self.outcome["error"] = error

        self.thread = threading.Thread(target=run, name=self.name)
        self.thread.start()

    def join(self) -> None:
        assert self.thread is not None
        self.thread.join(timeout=30)
        assert not self.thread.is_alive()


class LockSpy:
    """Spies on the two row locks a credential change takes.

    The thread named `holder` pauses after its first lock, until `release()`. Every
    other racer records its backend before its first lock, so the test can see it
    wait.
    """

    def __init__(self, monkeypatch, racers: dict[str, Racer], holder: str) -> None:
        self.racers = racers
        self.holder = holder
        self.locked = threading.Event()
        self.go = threading.Event()
        self.calls: list[tuple[str, str]] = []
        for name in ("lock_owner", "lock_live_session"):
            monkeypatch.setattr(repository, name, self._wrap(name))

    def _wrap(self, name: str) -> Callable[..., bool]:
        real = getattr(repository, name)

        def spy(unit, *args: Any, **kwargs: Any) -> bool:
            thread = threading.current_thread().name
            first = all(t != thread for t, _ in self.calls)
            self.calls.append((thread, name))
            racer = self.racers.get(thread)
            if first and racer is not None and thread != self.holder:
                racer.pid = unit.session.scalar(text("SELECT pg_backend_pid()"))
            result: bool = real(unit, *args, **kwargs)
            if first and thread == self.holder:
                self.locked.set()
                assert self.go.wait(WAIT_S)
            return result

        return spy

    def release(self) -> None:
        self.go.set()


def wait_until_blocked(migrator_engine: Engine, racer: Racer) -> None:
    """Wait until `racer`'s database backend waits on a lock another backend holds."""
    deadline = time.monotonic() + WAIT_S
    while time.monotonic() < deadline:
        assert racer.thread is not None
        if not racer.thread.is_alive():
            pytest.fail(f"{racer.name} finished without waiting: {racer.outcome}")
        if racer.pid is not None:
            with migrator_engine.connect() as c:
                if c.scalar(BLOCKED, {"pid": racer.pid}):
                    return
        time.sleep(0.02)
    pytest.fail(f"{racer.name} never waited")


def test_two_credential_changes_at_once_run_one_after_the_other(
    signed_in, clock, migrator_engine, monkeypatch
):
    deps = deps_of(signed_in)
    principal = principal_of(migrator_engine, signed_in)
    racers = {
        "first": Racer("first", change_credential("password", deps, principal, clock)),
        "second": Racer(
            "second", change_credential("recovery-codes", deps, principal, clock)
        ),
    }
    spy = LockSpy(monkeypatch, racers, holder="first")
    first, second = racers["first"], racers["second"]
    try:
        first.start()
        assert spy.locked.wait(WAIT_S)
        second.start()
        # The second waits for the owner row, before it touches any session.
        wait_until_blocked(migrator_engine, second)
        assert [name for thread, name in spy.calls if thread == "second"] == [
            "lock_owner"
        ]
    finally:
        spy.release()
        for racer in (first, second):
            if racer.thread is not None:
                racer.join()
    assert "error" not in first.outcome, first.outcome
    assert "error" not in second.outcome, second.outcome
    # Both committed, one after the other: two version increments, no deadlock.
    assert owner_row(migrator_engine, signed_in.owner.owner_id).version == 3
    actions = [row.action for row in rows(migrator_engine, AUDIT_ROWS)]
    assert actions.count("auth.password_changed") == 1
    assert actions.count("auth.recovery_codes_regenerated") == 1


def recovery_opening(api_uow: UowFactory, owner: SeededOwner, clock) -> SessionOpening:
    """A recovery-code sign-in of `owner` that checked credential version 1."""
    with api_uow(None) as unit:
        [(code_id, _), *_] = repository.signin_recovery_codes(unit, owner.owner_id)
    return SessionOpening(
        session_id=new_id(),
        owner_id=owner.owner_id,
        token_hash=hash_session_token(new_session_token()),
        at=clock.now(),
        absolute_expires_at=clock.now() + timedelta(hours=12),
        totp_step=None,
        recovery_code_id=code_id,
        user_agent_class="other",
        attempt_id=new_id(),
        login_hash=login_fingerprint(owner.login, FINGERPRINT_KEY),
        audit_id=new_id(),
        correlation_id=str(new_id()),
        expected_version=1,
    )


def session_change(
    name: str, deps: IdentityDeps, principal: Principal
) -> Callable[[], object]:
    if name == "password":
        request = PasswordChangeRequest(new_password=secrets.token_urlsafe(18))
        return lambda: commands.change_password(deps, principal, request)
    return lambda: commands.revoke_sessions(deps, principal, keep_current=True)


@pytest.mark.parametrize("change", ["password", "revoke-all"])
def test_a_recovery_code_sign_in_that_goes_first_makes_the_change_wait(
    signed_in, api_uow, clock, migrator_engine, monkeypatch, *, change
):
    """The sign-in holds the owner row and has revoked the other sessions. The change
    (a password change or revoke-all) waits for the owner row, not a session row, and
    runs after the sign-in commits: no deadlock. The sign-in revoked the session that
    asked for the change, so the change is refused."""
    deps = deps_of(signed_in)
    principal = principal_of(migrator_engine, signed_in)
    opening = recovery_opening(api_uow, signed_in.owner, clock)
    racers = {"change": Racer("change", session_change(change, deps, principal))}
    spy = LockSpy(monkeypatch, racers, holder="sign-in")
    racer = racers["change"]
    try:
        with api_uow(None) as unit:
            repository.open_session(unit, opening)
            racer.start()
            wait_until_blocked(migrator_engine, racer)
            unit.commit()
    finally:
        racer.join()
    # The change waited on the owner row: that was its first lock.
    assert spy.calls[0] == ("change", "lock_owner")
    revoked = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    assert isinstance(racer.outcome.get("error"), Unauthenticated), racer.outcome
    assert owner_row(migrator_engine, signed_in.owner.owner_id).version == 1
    assert revoked[opening.session_id] is None
    assert revoked[principal.session_id] == clock.now()


@pytest.mark.parametrize("change", ["password", "revoke-all"])
def test_a_change_that_goes_first_makes_the_recovery_code_sign_in_wait(
    signed_in, api_uow, clock, migrator_engine, monkeypatch, *, change
):
    """The change holds the owner row. The recovery-code sign-in waits for it, then
    sees the change: a password change refuses it (KP003); after revoke-all, which
    changes no credential, it opens its session. No deadlock either way."""
    deps = deps_of(signed_in)
    principal = principal_of(migrator_engine, signed_in)
    opening = recovery_opening(api_uow, signed_in.owner, clock)

    def sign_in_with_code() -> None:
        with api_uow(None) as unit:
            sign_in_racer.pid = unit.session.scalar(text("SELECT pg_backend_pid()"))
            repository.open_session(unit, opening)
            unit.commit()

    sign_in_racer = Racer("sign-in", sign_in_with_code)
    racers = {"change": Racer("change", session_change(change, deps, principal))}
    spy = LockSpy(monkeypatch, racers, holder="change")
    change_racer = racers["change"]
    try:
        change_racer.start()
        assert spy.locked.wait(WAIT_S)
        sign_in_racer.start()
        wait_until_blocked(migrator_engine, sign_in_racer)
    finally:
        spy.release()
        change_racer.join()
        if sign_in_racer.thread is not None:
            sign_in_racer.join()
    assert "error" not in change_racer.outcome, change_racer.outcome
    # The change took the owner row before anything else.
    assert spy.calls[0] == ("change", "lock_owner")
    revoked = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    codes = rows(migrator_engine, CODE_ROWS, id=signed_in.owner.owner_id)
    if change == "password":
        assert isinstance(sign_in_racer.outcome.get("error"), SignInRefused)
        assert opening.session_id not in revoked
        assert all(row.used_at is None for row in codes)
        assert revoked[principal.session_id] is None
    else:
        assert "error" not in sign_in_racer.outcome, sign_in_racer.outcome
        assert revoked[opening.session_id] is None
        assert revoked[principal.session_id] == clock.now()


def own_command(
    name: str, deps: IdentityDeps, principal: Principal
) -> Callable[[], object]:
    """A command of `principal`'s session that changes no credential."""
    if name == "revoke-all":
        return lambda: commands.revoke_sessions(deps, principal, keep_current=True)
    return lambda: commands.start_totp_enrolment(deps, principal)


@pytest.mark.parametrize("command", ["revoke-all", "totp-enrolment"])
def test_a_command_whose_session_is_revoked_while_it_waits_changes_nothing(
    signed_in, api_uow, clock, migrator_engine, monkeypatch, *, command
):
    """A recovery-code sign-in holds the owner row and has revoked the caller's
    session. The caller's command waits for the owner row, then finds its own session
    revoked: 401, and the session that the sign-in opened stays as it is."""
    deps = deps_of(signed_in)
    principal = principal_of(migrator_engine, signed_in)
    before = owner_row(migrator_engine, signed_in.owner.owner_id)
    opening = recovery_opening(api_uow, signed_in.owner, clock)
    racers = {"command": Racer("command", own_command(command, deps, principal))}
    spy = LockSpy(monkeypatch, racers, holder="sign-in")
    racer = racers["command"]
    try:
        with api_uow(None) as unit:
            repository.open_session(unit, opening)
            racer.start()
            wait_until_blocked(migrator_engine, racer)
            unit.commit()
    finally:
        racer.join()
    error = racer.outcome.get("error")
    assert isinstance(error, Unauthenticated), racer.outcome
    assert error.code == "unauthenticated"
    # Only the sign-in revoked a session: the caller's. Its new session is live.
    revoked = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    assert revoked == {principal.session_id: clock.now(), opening.session_id: None}
    # The command wrote nothing: no enrolment, no audit event, no credential.
    assert rows(migrator_engine, ENROLMENT_ROWS) == []
    actions = {row.action for row in rows(migrator_engine, AUDIT_ROWS)}
    assert not actions & {"auth.sessions_revoked", "auth.totp_enrolment_started"}
    assert owner_row(migrator_engine, signed_in.owner.owner_id) == before
    # The command waited on the owner row, then checked its own session.
    assert spy.calls[:2] == [
        ("command", "lock_owner"),
        ("command", "lock_live_session"),
    ]


# --- Nothing leaks --------------------------------------------------------------------


def test_no_secret_reaches_the_audit_trail_a_log_or_a_response(
    stepped_up, other_session, clock, migrator_engine, logged
):
    new_password = secrets.token_urlsafe(18)
    short_password = secrets.token_urlsafe(6)
    refused = stepped_up.post(PASSWORD, json={"new_password": short_password})
    changed = stepped_up.post(PASSWORD, json={"new_password": new_password})
    regenerated = stepped_up.post(RECOVERY_CODES)
    started = stepped_up.post(ENROLMENTS)
    enrolment_id, secret = (
        UUID(started.json()["enrolment_id"]),
        started.json()["secret"],
    )
    uri = started.json()["provisioning_uri"]
    bad_code, good_code = wrong_code(secret, clock), code_at(secret, clock)
    wrong = stepped_up.post(confirm_path(enrolment_id), json={"totp_code": bad_code})
    right = stepped_up.post(confirm_path(enrolment_id), json={"totp_code": good_code})
    responses = [refused, changed, regenerated, started, wrong, right]
    assert [r.status_code for r in responses] == [422, 204, 200, 201, 401, 204]

    codes = regenerated.json()["codes"]
    shown_once = {**dict.fromkeys(codes, regenerated), secret: started, uri: started}
    secrets_ = [new_password, short_password, bad_code, good_code, *shown_once]
    audit_text = repr(rows(migrator_engine, AUDIT_ROWS))
    log_text = logged()
    assert log_text  # the JSON handler and the capture saw the requests
    for value in secrets_:
        assert value not in audit_text
        assert value not in log_text
    for response in responses:
        for value in (new_password, short_password, bad_code, good_code):
            assert value not in response.text
        for value, where in shown_once.items():
            assert (value in response.text) is (response is where)

    # The details of every audit row are a fixed shape of labels and counts.
    shapes: dict[str, set[frozenset[str]]] = {}
    for row in rows(migrator_engine, AUDIT_ROWS):
        shapes.setdefault(row.action, set()).add(frozenset(row.details))
    assert shapes["auth.password_changed"] == {frozenset({"sessions_revoked"})}
    assert shapes["auth.recovery_codes_regenerated"] == {
        frozenset({"count", "sessions_revoked"})
    }
    assert shapes["auth.totp_enrolment_started"] == {frozenset()}
    assert shapes["auth.totp_reenrolled"] == {frozenset({"sessions_revoked"})}
    assert shapes["auth.step_up"] == {frozenset(), frozenset({"reason"})}
