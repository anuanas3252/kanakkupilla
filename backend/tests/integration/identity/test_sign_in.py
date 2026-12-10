"""Sign-in through the real app, as kanakku_api (Task 18; ACC-01, ACC-02, SEC-04,
SEC-05, SEC-07; SR-12, SR-20).

`api_client` is the app that uvicorn runs, built by `build_app` on this worker's
database. Time comes only from the `clock` fixture. The tests read what sign-in wrote
as the migrator (ruling G5), never through the code under test.

Every credential or code failure must look the same to the caller: the same status
and the same body, `SIGN_IN_FAILED`. Only a throttled attempt differs (429 with
`Retry-After`), and the throttle counts failures whatever login was typed.
"""

import dataclasses
import hashlib
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

import argon2
import pytest
from fastapi import APIRouter, Depends
from httpx2 import Response
from sqlalchemy import Engine, text
from starlette.testclient import TestClient

from kanakku.kernel.clock import FixedClock
from kanakku.kernel.ids import new_id
from kanakku.modules.identity import commands, repository
from kanakku.modules.identity.domain.login import login_fingerprint
from kanakku.modules.identity.domain.passwords import DUMMY_HASH, verify_password
from kanakku.modules.identity.domain.recovery import verify_recovery_code
from kanakku.platform.security.crypto import derive_key
from kanakku.platform.security.csrf import CSRF_HEADER, csrf_token_for
from kanakku.platform.security.principal import Principal
from kanakku.platform.security.session import SESSION_COOKIE, hash_session_token
from kanakku.platform.web.dependencies import current_principal
from tests.factories.identity import OWNER_PASSWORD, RFC_SECRET, SeededOwner
from tests.integration.api_clients import (
    ORIGIN,
    SIGN_IN,
    TEST_APP_KEY,
    SignedIn,
    open_api_client,
    totp_code,
)
from tests.integration.harness import give_up_on_locks

CSRF_KEY = derive_key(TEST_APP_KEY, b"csrf")
FINGERPRINT_KEY = derive_key(TEST_APP_KEY, b"login-fingerprint")
ABSOLUTE = timedelta(hours=12)
TOTP_STEP = timedelta(seconds=30)
PROBE = "/api/v1/probe"

FIREFOX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"
IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15"
    " (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)

SIGN_IN_FAILED = {
    "type": "/problems/unauthenticated",
    "title": "Authentication required",
    "status": 401,
    "code": "unauthenticated",
    "detail": "Sign-in failed.",
}
THROTTLED = {
    "type": "/problems/rate_limited",
    "title": "Too many requests",
    "status": 429,
    "code": "rate_limited",
    "detail": "Too many failed attempts. Try again later.",
}

SESSIONS = text(
    "SELECT id, owner_id, token_hash, created_at, last_seen_at, absolute_expires_at,"
    " revoked_at, step_up_at, user_agent_class FROM identity.sessions ORDER BY id"
)
ATTEMPTS = text(
    "SELECT login_hash, succeeded, reason, at FROM identity.signin_attempts ORDER BY id"
)
AUDIT = text(
    "SELECT owner_id, actor, action, object_type, object_id, result, correlation_id,"
    " details FROM audit.events ORDER BY id"
)
RECOVERY_CODES = text(
    "SELECT id, code_hash, used_at FROM identity.recovery_codes ORDER BY id"
)
TOTP_LAST_STEP = text("SELECT totp_last_step FROM identity.owners")
SEED_FAILURE = text(
    "INSERT INTO identity.signin_attempts (id, login_hash, succeeded, reason, at)"
    " VALUES (:id, :hash, false, 'bad_credentials', :at)"
)


# --- Helpers --------------------------------------------------------------------------


def wrong_password(owner: SeededOwner) -> str:
    return owner.password[::-1]


def wrong_totp_code(owner: SeededOwner, clock: FixedClock) -> str:
    """A six-digit code that no step in the accepted window gives."""
    window = {
        totp_code(owner, FixedClock(clock.now() + offset * TOTP_STEP))
        for offset in (-1, 0, 1)
    }
    code = totp_code(owner, clock)
    while code in window:
        code = f"{(int(code) + 1) % 1_000_000:06d}"
    return code


def sign_in(
    client: TestClient,
    owner: SeededOwner,
    clock: FixedClock,
    *,
    headers: dict[str, str] | None = None,
    **fields: Any,
) -> Response:
    """Post a sign-in. By default the owner's login, password, and current TOTP code."""
    body: dict[str, Any] = {"login": owner.login, "password": owner.password}
    if "recovery_code" not in fields:
        body["totp_code"] = totp_code(owner, clock)
    body.update(fields)
    return client.post(SIGN_IN, json=body, headers=headers)


def problem(response: Response) -> dict[str, Any]:
    """The problem body without its correlation ID, which must match the header."""
    assert response.headers["content-type"] == "application/problem+json"
    body: dict[str, Any] = response.json()
    assert body.pop("correlation_id") == response.headers["X-Correlation-ID"]
    return body


def rows(engine: Engine, statement) -> list[Any]:
    with engine.connect() as conn:
        return list(conn.execute(statement))


def fingerprint(login: str) -> bytes:
    return login_fingerprint(login, FINGERPRINT_KEY)


def assert_failure_recorded(
    migrator_engine: Engine, response: Response, owner: SeededOwner, reason: str
) -> None:
    """The last attempt is a counted failure, with one audit row for the owner."""
    assert rows(migrator_engine, ATTEMPTS)[-1][:3] == (
        fingerprint(owner.login),
        False,
        reason,
    )
    audit = rows(migrator_engine, AUDIT)[-1]
    assert audit._asdict() == {
        "owner_id": owner.owner_id,
        "actor": "system",
        "action": "auth.signin",
        "object_type": None,
        "object_id": None,
        "result": "failure",
        "correlation_id": response.headers["X-Correlation-ID"],
        "details": {"reason": reason},
    }


@pytest.fixture
def password_checks(monkeypatch) -> list[str]:
    """The stored hash of every password check that sign-in runs, in order."""
    checks: list[str] = []

    def spy(stored_hash: str, pw: str) -> bool:
        checks.append(stored_hash)
        return verify_password(stored_hash, pw)

    monkeypatch.setattr(commands, "verify_password", spy)
    return checks


@pytest.fixture
def argon2_calls(monkeypatch) -> list[str]:
    """The hash of every Argon2 verify in the process, whatever called it."""
    calls: list[str] = []
    real_verify = argon2.PasswordHasher.verify

    def spy(self, hash, password):
        calls.append(hash)
        return real_verify(self, hash, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", spy)
    return calls


# --- Success --------------------------------------------------------------------------


def test_sign_in_with_totp_sets_host_cookie(api_client, owner, clock, migrator_engine):
    response = sign_in(api_client, owner, clock, headers={"User-Agent": FIREFOX})
    assert response.status_code == 200, response.text
    token = api_client.cookies[SESSION_COOKIE]

    # One cookie, with exactly the __Host- attributes: no Domain, and Max-Age is the
    # absolute lifetime.
    [set_cookie] = response.headers.get_list("set-cookie")
    name_value, *attributes = [part.strip() for part in set_cookie.split(";")]
    assert name_value == f"{SESSION_COOKIE}={token}"
    assert set(attributes) == {
        "HttpOnly",
        "Max-Age=43200",
        "Path=/",
        "SameSite=lax",
        "Secure",
    }
    assert response.headers["cache-control"] == "no-store"

    # The body carries the CSRF token of this session, never the session token.
    body = response.json()
    assert token not in response.text
    assert set(body) == {
        "session_id",
        "login",
        "csrf_token",
        "absolute_expires_at",
        "step_up_valid_until",
    }
    assert body["login"] == "owner"
    assert body["csrf_token"] == csrf_token_for(token, CSRF_KEY)
    assert datetime.fromisoformat(body["absolute_expires_at"]) == clock.now() + ABSOLUTE
    assert body["step_up_valid_until"] is None

    [session] = rows(migrator_engine, SESSIONS)
    assert session._asdict() == {
        "id": UUID(body["session_id"]),
        "owner_id": owner.owner_id,
        "token_hash": hash_session_token(token),
        "created_at": clock.now(),
        "last_seen_at": clock.now(),
        "absolute_expires_at": clock.now() + ABSOLUTE,
        "revoked_at": None,
        "step_up_at": None,
        "user_agent_class": "desktop",
    }
    [audit] = rows(migrator_engine, AUDIT)
    assert audit._asdict() == {
        "owner_id": owner.owner_id,
        "actor": "owner",
        "action": "auth.signin",
        "object_type": "identity.session",
        "object_id": session.id,
        "result": "success",
        "correlation_id": response.headers["X-Correlation-ID"],
        "details": {"method": "totp"},
    }
    [attempt] = rows(migrator_engine, ATTEMPTS)
    assert attempt._asdict() == {
        "login_hash": fingerprint("owner"),
        "succeeded": True,
        "reason": "ok",
        "at": clock.now(),
    }
    # The step of the code is now used.
    step = int(clock.now().timestamp()) // 30
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(step,)]


def test_the_login_fingerprint_is_keyed(api_client, owner, clock, migrator_engine):
    assert sign_in(api_client, owner, clock).status_code == 200
    [attempt] = rows(migrator_engine, ATTEMPTS)
    # A plain SHA-256 of the login could be reversed with a dictionary.
    assert attempt.login_hash != hashlib.sha256(b"owner").digest()
    assert attempt.login_hash == login_fingerprint("owner", FINGERPRINT_KEY)


def test_sign_in_normalizes_login(api_client, owner, clock, migrator_engine):
    response = sign_in(api_client, owner, clock, login=" OWNER ")
    assert response.status_code == 200, response.text
    assert response.json()["login"] == "owner"
    assert rows(migrator_engine, ATTEMPTS)[0].login_hash == fingerprint("owner")


def test_the_session_passes_the_gate(api_settings, owner, clock):
    # The gate and sign-in must agree on the cookie, the session, and the CSRF key.
    router = APIRouter()

    @router.post(PROBE, operation_id="postProbe")
    def post_probe(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> dict[str, str]:
        return {"owner_id": str(principal.owner_id)}

    with open_api_client(api_settings, clock, extra_routers=[router]) as client:
        response = sign_in(client, owner, clock)
        assert response.status_code == 200
        session = SignedIn(
            client=client,
            owner=owner,
            csrf_token=response.json()["csrf_token"],
            session_token=client.cookies[SESSION_COOKIE],
        )

        ok = session.post(PROBE)
        assert ok.status_code == 200
        assert ok.json() == {"owner_id": str(owner.owner_id)}
        refused = client.post(PROBE)
        assert refused.status_code == 403
        assert problem(refused)["code"] == "csrf_failed"
        wrong = session.post(PROBE, headers={CSRF_HEADER: CSRF_KEY.hex()})
        assert problem(wrong)["code"] == "csrf_failed"


def test_the_signed_in_fixture_holds_a_live_session(signed_in, migrator_engine):
    [session] = rows(migrator_engine, SESSIONS)
    assert session.token_hash == hash_session_token(signed_in.session_token)
    assert session.owner_id == signed_in.owner.owner_id
    assert signed_in.csrf_token == csrf_token_for(signed_in.session_token, CSRF_KEY)
    assert signed_in.unsafe_headers() == {
        "Origin": ORIGIN,
        CSRF_HEADER: signed_in.csrf_token,
    }
    # Its secrets stay out of its repr.
    for secret in (signed_in.session_token, signed_in.csrf_token):
        assert secret not in repr(signed_in)


def test_the_api_connects_as_kanakku_api(api_client):
    with api_client.app.state.engine.connect() as conn:
        assert conn.scalar(text("SELECT current_user")) == "kanakku_api"
        name = conn.scalar(text("SELECT current_setting('application_name')"))
    assert name == "kanakku-api"


def test_readiness_is_served_by_the_api(api_client):
    response = api_client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


# --- Failures look the same -----------------------------------------------------------


def test_wrong_password_and_unknown_login_look_identical(api_client, owner, clock):
    wrong = sign_in(api_client, owner, clock, password=wrong_password(owner))
    unknown = sign_in(api_client, owner, clock, login="nobody")
    assert wrong.status_code == unknown.status_code == 401
    assert problem(wrong) == problem(unknown) == SIGN_IN_FAILED
    for response in (wrong, unknown):
        assert "set-cookie" not in response.headers
    assert SESSION_COOKIE not in api_client.cookies


def test_an_unknown_login_pays_for_argon2_against_the_dummy_hash(
    api_client, owner, clock, password_checks
):
    for login in ("nobody", "a b", "\x00"):
        password_checks.clear()
        response = sign_in(api_client, owner, clock, login=login)
        assert problem(response) == SIGN_IN_FAILED
        assert password_checks == [DUMMY_HASH], login
    # The control: a known login checks the stored hash, not the dummy one.
    password_checks.clear()
    sign_in(api_client, owner, clock, password=wrong_password(owner))
    assert len(password_checks) == 1
    assert password_checks[0] != DUMMY_HASH
    assert password_checks[0].startswith("$argon2id$")


@pytest.mark.parametrize("login", ["nobody", "a b", "\x00", ""])
def test_unknown_and_malformed_logins_are_recorded_as_bad_credentials(
    api_client, owner, clock, migrator_engine, login
):
    response = sign_in(api_client, owner, clock, login=login)
    assert problem(response) == SIGN_IN_FAILED
    [attempt] = rows(migrator_engine, ATTEMPTS)
    assert attempt[:3] == (
        login_fingerprint(login, FINGERPRINT_KEY),
        False,
        "bad_credentials",
    )
    [audit] = rows(migrator_engine, AUDIT)
    assert (audit.owner_id, audit.actor, audit.result) == (
        owner.owner_id,
        "system",
        "failure",
    )
    assert audit.details == {"reason": "bad_credentials"}


def test_wrong_password_is_recorded(api_client, owner, clock, migrator_engine):
    response = sign_in(api_client, owner, clock, password=wrong_password(owner))
    assert problem(response) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, response, owner, "bad_credentials")
    assert rows(migrator_engine, SESSIONS) == []


def test_sign_in_without_any_owner_fails_the_same_way(
    api_client, clock, migrator_engine
):
    nobody = SeededOwner(
        owner_id=UUID(int=0),
        login="owner",
        password=OWNER_PASSWORD,
        totp_secret=RFC_SECRET,
        recovery_codes=[],
    )
    response = sign_in(api_client, nobody, clock)
    assert problem(response) == SIGN_IN_FAILED
    # Counted, but there is no owner to audit for (ruling T12).
    [attempt] = rows(migrator_engine, ATTEMPTS)
    assert (attempt.succeeded, attempt.reason) == (False, "bad_credentials")
    assert rows(migrator_engine, AUDIT) == []


def test_wrong_totp_is_rejected_and_recorded(api_client, owner, clock, migrator_engine):
    code = wrong_totp_code(owner, clock)
    response = sign_in(api_client, owner, clock, totp_code=code)
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, response, owner, "bad_code")
    assert rows(migrator_engine, SESSIONS) == []
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(0,)]


def test_totp_code_cannot_be_used_twice(
    api_client, owner, clock, migrator_engine, monkeypatch
):
    assert sign_in(api_client, owner, clock).status_code == 200
    # The application refuses the used step itself; the database check (KP001) is
    # the second line, for races only, so the replay never reaches open_session.
    openings: list[object] = []
    real_open = repository.open_session

    def counting_open(unit, opening):
        openings.append(opening)
        return real_open(unit, opening)

    monkeypatch.setattr(repository, "open_session", counting_open)
    again = sign_in(api_client, owner, clock)
    assert again.status_code == 401
    assert problem(again) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, again, owner, "bad_code")
    assert len(rows(migrator_engine, SESSIONS)) == 1
    assert openings == []


def test_a_replay_that_only_the_database_sees_is_the_same_failure(
    api_client, owner, clock, migrator_engine, monkeypatch
):
    # Two sign-ins with one code race: the second read the owner before the first
    # committed. Simulate it with a stale read, so only identity.open_session's
    # atomic step check (KP001) can refuse it.
    assert sign_in(api_client, owner, clock).status_code == 200
    real_lookup = repository.signin_lookup

    def stale_lookup(unit, login):
        found = real_lookup(unit, login)
        return None if found is None else dataclasses.replace(found, totp_last_step=0)

    monkeypatch.setattr(repository, "signin_lookup", stale_lookup)
    again = sign_in(api_client, owner, clock)
    assert again.status_code == 401
    assert problem(again) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, again, owner, "bad_code")
    assert len(rows(migrator_engine, SESSIONS)) == 1


# --- The credential version -----------------------------------------------------------


def test_sign_in_passes_the_credential_version_it_checked(
    api_client, owner, clock, migrator_engine, monkeypatch
):
    # An owner whose credentials changed several times: the session opens only if
    # sign-in hands identity.open_session the version it read with the credentials.
    with migrator_engine.begin() as conn:
        conn.execute(text("UPDATE identity.owners SET version = 5"))
    openings: list[Any] = []
    real_open = repository.open_session

    def spy(unit, opening):
        openings.append(opening)
        return real_open(unit, opening)

    monkeypatch.setattr(repository, "open_session", spy)
    response = sign_in(api_client, owner, clock)
    assert response.status_code == 200, response.text
    assert [opening.expected_version for opening in openings] == [5]


@pytest.mark.parametrize("factor", ["totp", "recovery_code"])
def test_a_credential_change_during_sign_in_is_the_same_failure(
    api_client, owner, clock, migrator_engine, monkeypatch, *, factor
):
    # The sign-in checked the credentials, then a credential change committed before
    # it opened its session. Only identity.open_session's version check (KP003) sees
    # that: the step is fresh and the code unused, so no other check refuses it.
    real_open = repository.open_session

    def change_then_open(unit, opening):
        with migrator_engine.begin() as conn:
            give_up_on_locks(conn)
            conn.execute(text("UPDATE identity.owners SET version = version + 1"))
        return real_open(unit, opening)

    monkeypatch.setattr(repository, "open_session", change_then_open)
    fields = (
        {"recovery_code": owner.recovery_codes[0]} if factor == "recovery_code" else {}
    )
    response = sign_in(api_client, owner, clock, **fields)
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, response, owner, "bad_code")
    # The refusal rolled back whole: no session, no used step, no burnt code.
    assert rows(migrator_engine, SESSIONS) == []
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(0,)]
    assert all(row.used_at is None for row in rows(migrator_engine, RECOVERY_CODES))


# --- Recovery codes -------------------------------------------------------------------


def test_recovery_code_sign_in_revokes_other_sessions_and_burns_code(
    api_client, api_settings, owner, clock, migrator_engine
):
    assert sign_in(api_client, owner, clock).status_code == 200
    [laptop] = rows(migrator_engine, SESSIONS)
    clock.advance(timedelta(minutes=1))
    code = owner.recovery_codes[0]

    with open_api_client(api_settings, clock) as phone:
        response = sign_in(
            phone, owner, clock, recovery_code=code, headers={"User-Agent": IPHONE}
        )
        assert response.status_code == 200, response.text
        phone_token = phone.cookies[SESSION_COOKIE]

    by_id = {row.id: row for row in rows(migrator_engine, SESSIONS)}
    new = by_id[UUID(response.json()["session_id"])]
    assert new.token_hash == hash_session_token(phone_token)
    assert (new.revoked_at, new.user_agent_class) == (None, "mobile")
    assert by_id[laptop.id].revoked_at == clock.now()

    # Exactly the code that was typed is burnt.
    used = [row for row in rows(migrator_engine, RECOVERY_CODES) if row.used_at]
    assert [row.used_at for row in used] == [clock.now()]
    assert verify_recovery_code(used[0].code_hash, code)

    audit = rows(migrator_engine, AUDIT)[-1]
    assert (audit.action, audit.result, audit.details) == (
        "auth.signin",
        "success",
        {"method": "recovery_code"},
    )
    assert audit.object_id == new.id

    # The code works once.
    again = sign_in(api_client, owner, clock, recovery_code=code)
    assert again.status_code == 401
    assert problem(again) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, again, owner, "bad_code")


def test_a_recovery_code_may_be_typed_in_any_spelling(api_client, owner, clock):
    typed = f"  {owner.recovery_codes[1].upper().replace('-', ' ')} "
    response = sign_in(api_client, owner, clock, recovery_code=typed)
    assert response.status_code == 200, response.text


def test_a_burnt_code_that_only_the_database_sees_is_the_same_failure(
    api_client, owner, clock, migrator_engine, monkeypatch
):
    # Two sign-ins with one recovery code race: the second read the unused codes
    # before the first burnt its code. A stale read leaves only identity.open_session's
    # check (KP002) to refuse it.
    real_codes = repository.signin_recovery_codes
    first_read: dict[UUID, Any] = {}

    def stale_codes(unit, owner_id):
        if owner_id not in first_read:
            first_read[owner_id] = real_codes(unit, owner_id)
        return first_read[owner_id]

    monkeypatch.setattr(repository, "signin_recovery_codes", stale_codes)
    code = owner.recovery_codes[0]
    assert sign_in(api_client, owner, clock, recovery_code=code).status_code == 200
    again = sign_in(api_client, owner, clock, recovery_code=code)
    assert again.status_code == 401
    assert problem(again) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, again, owner, "bad_code")
    # The refused attempt rolled back whole: the first session was not revoked.
    [session] = rows(migrator_engine, SESSIONS)
    assert session.revoked_at is None


def test_wrong_recovery_code_is_rejected(api_client, owner, clock, migrator_engine):
    response = sign_in(api_client, owner, clock, recovery_code="aaaa-bbbb-cccc")
    assert problem(response) == SIGN_IN_FAILED
    assert_failure_recorded(migrator_engine, response, owner, "bad_code")
    assert all(row.used_at is None for row in rows(migrator_engine, RECOVERY_CODES))


def test_recovery_code_work_does_not_show_whether_the_password_matched(
    api_client, owner, clock, argon2_calls
):
    # A recovery-code sign-in verifies the password, then the code against 10 hashes
    # (the unused codes, padded with the dummy hash), whatever happened before.
    attempts = [
        {"password": wrong_password(owner), "recovery_code": owner.recovery_codes[0]},
        {"recovery_code": "aaaa-bbbb-cccc"},
        {"recovery_code": owner.recovery_codes[0]},
    ]
    counts = []
    for fields in attempts:
        argon2_calls.clear()
        sign_in(api_client, owner, clock, **fields)
        counts.append(len(argon2_calls))
    assert counts == [11, 11, 11]


# --- Input checks ---------------------------------------------------------------------


@pytest.mark.parametrize(
    "codes",
    [{}, {"totp_code": "123456", "recovery_code": "aaaa-bbbb-cccc"}],
    ids=["neither", "both"],
)
def test_sign_in_requires_exactly_one_code(api_client, owner, migrator_engine, codes):
    body = {"login": owner.login, "password": owner.password, **codes}
    response = api_client.post(SIGN_IN, json=body)
    assert response.status_code == 422
    found = problem(response)
    assert found["code"] == "validation_failed"
    assert [error["code"] for error in found["errors"]] == ["exactly_one_code"]
    assert rows(migrator_engine, ATTEMPTS) == []


def test_sign_in_rejects_oversized_password_with_422(
    api_client, owner, clock, migrator_engine, argon2_calls
):
    expected = {
        "type": "/problems/validation_failed",
        "title": "Validation failed",
        "status": 422,
        "code": "validation_failed",
        "errors": [
            {
                "loc": ["password"],
                "code": "too_long",
                "message": "Use at most 1,024 characters.",
            }
        ],
    }
    # 1,025 characters, and 57 characters that NFKC turns into 1,026.
    for password in ("x" * 1025, "\ufdfa" * 57):
        response = sign_in(api_client, owner, clock, password=password)
        assert response.status_code == 422
        assert problem(response) == expected
    # Over the coarse cap of the schema.
    response = sign_in(api_client, owner, clock, password="x" * 4097)
    assert response.status_code == 422
    assert [e["code"] for e in problem(response)["errors"]] == ["string_too_long"]
    # Refused before Argon2, and not a counted failure.
    assert argon2_calls == []
    assert rows(migrator_engine, ATTEMPTS) == []
    assert rows(migrator_engine, AUDIT) == []


def test_sign_in_requires_the_public_origin(api_client, owner, clock, migrator_engine):
    response = sign_in(
        api_client, owner, clock, headers={"Origin": "https://evil.test"}
    )
    assert response.status_code == 403
    assert problem(response)["code"] == "origin_mismatch"
    assert rows(migrator_engine, ATTEMPTS) == []


def test_sign_in_is_refused_in_maintenance(
    api_client, owner, clock, migrator_engine, set_maintenance
):
    set_maintenance(True, "restoring a backup")
    response = sign_in(api_client, owner, clock)
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"
    assert rows(migrator_engine, ATTEMPTS) == []
    assert rows(migrator_engine, SESSIONS) == []


# --- Throttle -------------------------------------------------------------------------


def test_sign_in_is_throttled_after_five_failures(
    api_client, owner, clock, migrator_engine, password_checks
):
    # Failures count whatever login was typed.
    for login in ("owner", "nobody", "owner", "someone", "owner", "a b"):
        response = sign_in(
            api_client, owner, clock, login=login, password=wrong_password(owner)
        )
        assert problem(response) == SIGN_IN_FAILED

    # The right credentials, too soon: refused before any password check.
    password_checks.clear()
    throttled = sign_in(api_client, owner, clock)
    assert throttled.status_code == 429
    assert int(throttled.headers["Retry-After"]) >= 1
    assert throttled.headers["Retry-After"] == "1"
    assert problem(throttled) == THROTTLED
    assert password_checks == []
    assert "set-cookie" not in throttled.headers

    # Audited, but not counted: a counted refusal would extend the lockout.
    assert len(rows(migrator_engine, ATTEMPTS)) == 6
    audit = rows(migrator_engine, AUDIT)
    assert len(audit) == 7
    assert audit[-1].details == {"reason": "throttled"}
    assert audit[-1].correlation_id == throttled.headers["X-Correlation-ID"]

    clock.advance(timedelta(seconds=2))
    response = sign_in(api_client, owner, clock)
    assert response.status_code == 200, response.text


def seed_failures(migrator_engine: Engine, at: datetime, count: int) -> None:
    """Write `count` earlier failed attempts at `at`, as the migrator (ruling G5)."""
    with migrator_engine.begin() as conn:
        for _ in range(count):
            conn.execute(
                SEED_FAILURE, {"id": new_id(), "hash": fingerprint("x"), "at": at}
            )


@pytest.mark.parametrize(
    "case",
    [
        (timedelta(minutes=15), True),  # the window includes its start
        (timedelta(minutes=15, microseconds=1), False),
    ],
    ids=["in-window", "just-outside"],
)
def test_the_throttle_counts_the_failures_of_the_last_fifteen_minutes(
    api_client, owner, clock, migrator_engine, case
):
    age, throttled = case
    # Six old failures and one now: seven in the window wait 2 s after the last.
    seed_failures(migrator_engine, clock.now() - age, 6)
    failed = sign_in(api_client, owner, clock, password=wrong_password(owner))
    assert failed.status_code == 401
    response = sign_in(api_client, owner, clock)
    if throttled:
        assert response.status_code == 429
        assert response.headers["Retry-After"] == "2"
    else:
        assert response.status_code == 200, response.text


# --- Nothing leaks --------------------------------------------------------------------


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


def test_no_credential_reaches_a_log_or_a_response(
    api_client, owner, clock, migrator_engine, logged
):
    code = totp_code(owner, clock)
    ok = sign_in(api_client, owner, clock)
    token = api_client.cookies[SESSION_COOKIE]
    responses = [
        ok,
        sign_in(api_client, owner, clock, password=wrong_password(owner)),
        sign_in(api_client, owner, clock, recovery_code=owner.recovery_codes[2]),
        sign_in(api_client, owner, clock, recovery_code="aaaa-bbbb-cccc"),
        sign_in(api_client, owner, clock, login="intruder.login"),
    ]
    assert ok.status_code == 200
    log_text = logged()
    assert log_text  # the JSON handler and the capture both saw the requests
    secrets_ = [owner.password, wrong_password(owner), code, token]
    secrets_ += [owner.recovery_codes[2], "aaaa-bbbb-cccc", "intruder.login"]
    secrets_ += [hash_session_token(token).hex()]
    audit_text = repr(rows(migrator_engine, AUDIT))
    for secret in secrets_:
        assert secret not in log_text
        assert secret not in audit_text
    for response in responses[1:]:
        for secret in secrets_:
            assert secret not in response.text
    # The session token travels only in Set-Cookie.
    assert token not in ok.text
