"""The session routes and step-up through the real app, as kanakku_api (Task 19; ACC-03,
SR-32, SEC-05, SEC-07; SR-02, SR-12, SR-20).

`api_client` is the app that uvicorn runs, built by `build_app` on this worker's
database. Time comes only from the `clock` fixture. The tests read what the routes
wrote as the migrator (ruling G5), never through the code under test. The migrator also
stands in for "another request revoked the session meanwhile" in the race tests.

A step-up failure must look like a sign-in failure: the same status and the same body,
whether the password or the code was wrong. A throttled step-up is not a wrong code: it
is 429 with `Retry-After`, and the throttle is the one sign-in uses.
"""

import dataclasses
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

import pytest
from fastapi import APIRouter, Depends
from httpx2 import Response
from sqlalchemy import Engine, text
from starlette.testclient import TestClient

from kanakku.kernel.clock import FixedClock
from kanakku.kernel.ids import new_id
from kanakku.modules.identity import commands, repository
from kanakku.modules.identity.domain.login import login_fingerprint
from kanakku.modules.identity.domain.passwords import verify_password
from kanakku.modules.identity.repository import SessionOpening
from kanakku.platform.config import Settings
from kanakku.platform.db.uow import UowFactory, make_uow_factory
from kanakku.platform.security.crypto import derive_key
from kanakku.platform.security.csrf import CSRF_HEADER, csrf_token_for
from kanakku.platform.security.principal import Principal
from kanakku.platform.security.session import (
    SESSION_COOKIE,
    hash_session_token,
    new_session_token,
)
from kanakku.platform.web.dependencies import require_step_up
from tests.factories.identity import SeededOwner, seed_owner
from tests.factories.principals import principal_for_tests
from tests.integration.api_clients import (
    SIGN_IN,
    TEST_APP_KEY,
    SignedIn,
    open_api_client,
    totp_code,
)
from tests.integration.harness import API_STATEMENT_TIMEOUT_MS, give_up_on_locks

SESSION = "/api/v1/auth/session"
SIGN_OUT = "/api/v1/auth/sign-out"
SESSIONS = "/api/v1/auth/sessions"
REVOKE_ALL = "/api/v1/auth/sessions/revoke-all"
STEP_UP = "/api/v1/auth/step-up"
PROBE = "/api/v1/probe/needs-step-up"

CSRF_KEY = derive_key(TEST_APP_KEY, b"csrf")
FINGERPRINT_KEY = derive_key(TEST_APP_KEY, b"login-fingerprint")
TOTP_STEP = timedelta(seconds=30)
ABSOLUTE = timedelta(hours=12)
IDLE = timedelta(minutes=30)
# Seeded sessions use TOTP steps far above any real one, so `open_session` accepts
# them; a test that seeds sessions this way makes no real TOTP check afterwards.
SEED_STEP = 1 << 40
MAX_LISTED = 100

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

SESSION_ROWS = text(
    "SELECT id, owner_id, created_at, last_seen_at, absolute_expires_at, revoked_at,"
    " step_up_at, user_agent_class FROM identity.sessions ORDER BY id"
)
ATTEMPT_ROWS = text(
    "SELECT login_hash, succeeded, reason, at FROM identity.signin_attempts ORDER BY id"
)
AUDIT_ROWS = text(
    "SELECT owner_id, actor, action, object_type, object_id, result, correlation_id,"
    " details FROM audit.events ORDER BY id"
)
TOTP_LAST_STEP = text("SELECT totp_last_step FROM identity.owners ORDER BY login")
REVOKE_ALL_SESSIONS = text("UPDATE identity.sessions SET revoked_at = now()")
SINGLE_OWNER_INDEX = (
    "CREATE UNIQUE INDEX owners_single_owner ON identity.owners ((true))"
)


# --- Helpers --------------------------------------------------------------------------


def rows(engine: Engine, statement: Any) -> list[Any]:
    with engine.connect() as conn:
        return list(conn.execute(statement))


def audit_of(engine: Engine, action: str) -> list[Any]:
    return [row for row in rows(engine, AUDIT_ROWS) if row.action == action]


def problem(response: Response) -> dict[str, Any]:
    """The problem body without its correlation ID, which must match the header."""
    assert response.headers["content-type"] == "application/problem+json"
    body: dict[str, Any] = response.json()
    assert body.pop("correlation_id") == response.headers["X-Correlation-ID"]
    return body


def fingerprint(login: str) -> bytes:
    return login_fingerprint(login, FINGERPRINT_KEY)


def current_step(clock: FixedClock) -> int:
    return int(clock.now().timestamp()) // 30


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
    body: dict[str, Any] = {"login": owner.login, "password": owner.password}
    if "recovery_code" not in fields:
        body["totp_code"] = totp_code(owner, clock)
    body.update(fields)
    return client.post(SIGN_IN, json=body, headers=headers)


def as_session(client: TestClient, owner: SeededOwner, response: Response) -> SignedIn:
    assert response.status_code == 200, response.text
    return SignedIn(
        client=client,
        owner=owner,
        csrf_token=response.json()["csrf_token"],
        session_token=client.cookies[SESSION_COOKIE],
    )


def step_up(
    session: SignedIn, owner: SeededOwner, clock: FixedClock, **fields: Any
) -> Response:
    """Post a step-up: the owner's password and the TOTP code at the clock's time."""
    body: dict[str, Any] = {
        "password": owner.password,
        "totp_code": totp_code(owner, clock),
    }
    body.update(fields)
    return session.post(STEP_UP, json=body)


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


def old_cookie(session: SignedIn) -> dict[str, str]:
    """A `Cookie` header that sends the session token however the cookie jar stands."""
    return {"Cookie": f"{SESSION_COOKIE}={session.session_token}"}


def assert_cookie_cleared(response: Response) -> None:
    """The response expires the `__Host-` cookie with exactly the attributes it needs.

    A browser accepts a `__Host-` cookie, even an expiring one, only with `Secure` and
    `Path=/` and without `Domain`.
    """
    [set_cookie] = response.headers.get_list("set-cookie")
    name_value, *attributes = [part.strip() for part in set_cookie.split(";")]
    assert name_value == f"{SESSION_COOKIE}="
    assert set(attributes) == {
        "HttpOnly",
        "Max-Age=0",
        "Path=/",
        "SameSite=Lax",
        "Secure",
    }
    assert len(attributes) == 5  # no repeated attribute


def open_extra_session(
    uow: UowFactory,
    owner: SeededOwner,
    *,
    at: datetime,
    step: int,
    absolute: timedelta = ABSOLUTE,
) -> tuple[UUID, str]:
    """Open a session through `identity.open_session`, as sign-in does. Return its id
    and its token. `step` must be above the owner's last TOTP step."""
    token = new_session_token()
    session_id = new_id()
    with uow(None) as unit:
        # The credential version, read the way sign-in reads it.
        found = repository.signin_lookup(unit, owner.login)
        assert found is not None
        opening = SessionOpening(
            session_id=session_id,
            owner_id=owner.owner_id,
            token_hash=hash_session_token(token),
            at=at,
            absolute_expires_at=at + absolute,
            totp_step=step,
            recovery_code_id=None,
            user_agent_class="desktop",
            attempt_id=new_id(),
            login_hash=fingerprint(owner.login),
            audit_id=new_id(),
            correlation_id=str(new_id()),
            expected_version=found.version,
        )
        repository.open_session(unit, opening)
        unit.commit()
    return session_id, token


@pytest.fixture
def password_checks(monkeypatch) -> list[str]:
    """The stored hash of every password check the commands run, in order."""
    checks: list[str] = []

    def spy(stored_hash: str, pw: str) -> bool:
        checks.append(stored_hash)
        return verify_password(stored_hash, pw)

    monkeypatch.setattr(commands, "verify_password", spy)
    return checks


@pytest.fixture
def step_writes(monkeypatch) -> list[int]:
    """The step of every `advance_totp_step` call: a step-up reaches it only with a
    code that proved a fresh step."""
    calls: list[int] = []
    real = repository.advance_totp_step

    def spy(unit, *, owner_id, step, expected_version):
        calls.append(step)
        return real(
            unit, owner_id=owner_id, step=step, expected_version=expected_version
        )

    monkeypatch.setattr(repository, "advance_totp_step", spy)
    return calls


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


@pytest.fixture
def other_session(api_settings, signed_in, clock) -> Iterator[SignedIn]:
    """A second session of the owner, from a client with its own cookie jar.

    It opens one TOTP step after `signed_in`, whose code the first sign-in used, and
    sends an iPhone `User-Agent`.
    """
    clock.advance(TOTP_STEP)
    with open_api_client(api_settings, clock) as client:
        response = sign_in(
            client, signed_in.owner, clock, headers={"User-Agent": IPHONE}
        )
        yield as_session(client, signed_in.owner, response)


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


@contextmanager
def two_clients(
    api_settings: Settings, owners: tuple[SeededOwner, ...], clock: FixedClock
) -> Iterator[tuple[SignedIn, SignedIn]]:
    """One signed-in client for each of two owners, at the same time."""
    with (
        open_api_client(api_settings, clock) as client_a,
        open_api_client(api_settings, clock) as client_b,
    ):
        owner_a, owner_b = owners
        yield (
            as_session(client_a, owner_a, sign_in(client_a, owner_a, clock)),
            as_session(client_b, owner_b, sign_in(client_b, owner_b, clock)),
        )


# --- The current session --------------------------------------------------------------


def test_current_session_returns_same_csrf_as_sign_in(api_client, owner, clock):
    signed = sign_in(api_client, owner, clock)
    assert signed.status_code == 200
    token = api_client.cookies[SESSION_COOKIE]

    current = api_client.get(SESSION)
    assert current.status_code == 200
    # The whole view is the sign-in's, the CSRF token included: it is recomputed from
    # the session token, which only the cookie holds.
    assert current.json() == signed.json()
    assert current.json()["csrf_token"] == csrf_token_for(token, CSRF_KEY)
    assert current.json()["login"] == "owner"
    assert current.json()["step_up_valid_until"] is None
    assert datetime.fromisoformat(
        current.json()["absolute_expires_at"]
    ) == clock.now() + timedelta(hours=12)
    # The body carries a CSRF token, so no cache may keep it. It never holds the
    # session token, and a read sets no cookie.
    assert current.headers["cache-control"] == "no-store"
    assert token not in current.text
    assert "set-cookie" not in current.headers


# --- Sign-out -------------------------------------------------------------------------


def test_sign_out_revokes_and_clears_cookie(signed_in, clock, migrator_engine):
    response = signed_in.post(SIGN_OUT)
    assert response.status_code == 204
    assert response.content == b""
    assert_cookie_cleared(response)

    [session] = rows(migrator_engine, SESSION_ROWS)
    assert session.revoked_at == clock.now()
    [audit] = audit_of(migrator_engine, "auth.signout")
    assert audit._asdict() == {
        "owner_id": signed_in.owner.owner_id,
        "actor": "owner",
        "action": "auth.signout",
        "object_type": "identity.session",
        "object_id": session.id,
        "result": "success",
        "correlation_id": response.headers["X-Correlation-ID"],
        "details": {},
    }

    # The client dropped the cookie, and the server refuses the old token as well.
    assert signed_in.client.cookies.get(SESSION_COOKIE) is None
    gone = signed_in.client.get(SESSION)
    assert gone.status_code == 401
    refused = signed_in.client.get(SESSION, headers=old_cookie(signed_in))
    assert refused.status_code == 401
    assert problem(refused)["code"] == "unauthenticated"


def test_sign_out_ends_only_the_current_session(
    signed_in, other_session, clock, migrator_engine
):
    assert signed_in.post(SIGN_OUT).status_code == 204
    assert other_session.get(SESSION).status_code == 200
    revoked = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    assert revoked[session_id_of(migrator_engine, signed_in)] == clock.now()
    assert revoked[session_id_of(migrator_engine, other_session)] is None


def test_signing_out_twice_is_refused_by_the_gate(signed_in, migrator_engine):
    assert signed_in.post(SIGN_OUT).status_code == 204
    again = signed_in.post(SIGN_OUT, headers=old_cookie(signed_in))
    assert again.status_code == 401
    assert problem(again)["code"] == "unauthenticated"
    assert "set-cookie" not in again.headers
    assert len(audit_of(migrator_engine, "auth.signout")) == 1


def test_sign_out_works_in_maintenance(signed_in, set_maintenance, migrator_engine):
    set_maintenance(True, "restoring a backup")
    # Maintenance refuses the other unsafe routes of the session ...
    for path, body in (
        (REVOKE_ALL, {}),
        (STEP_UP, {"password": "x", "totp_code": "123456"}),
    ):
        blocked = signed_in.post(path, json=body)
        assert blocked.status_code == 503, path
        assert blocked.headers["Retry-After"] == "60"
    assert rows(migrator_engine, SESSION_ROWS)[0].revoked_at is None

    # ... but not sign-out.
    response = signed_in.post(SIGN_OUT)
    assert response.status_code == 204
    assert_cookie_cleared(response)
    assert rows(migrator_engine, SESSION_ROWS)[0].revoked_at is not None
    assert len(audit_of(migrator_engine, "auth.signout")) == 1


# --- The session list -----------------------------------------------------------------


def test_list_sessions_marks_current(signed_in, other_session, clock):
    # `signed_in` opened at T, `other_session` at T+30s. Each request refreshes the
    # last-seen time of the session that sends it, so the sender is the newest.
    clock.advance(TOTP_STEP)
    first = signed_in.get(SESSIONS)
    assert first.status_code == 200
    items = first.json()["items"]
    assert [item["current"] for item in items] == [True, False]
    assert [item["user_agent_class"] for item in items] == ["other", "mobile"]
    assert [datetime.fromisoformat(item["last_seen_at"]) for item in items] == [
        clock.now(),
        clock.now() - TOTP_STEP,
    ]
    assert [datetime.fromisoformat(item["created_at"]) for item in items] == [
        clock.now() - 2 * TOTP_STEP,
        clock.now() - TOTP_STEP,
    ]

    # From the other client the marker moves to the other session.
    clock.advance(TOTP_STEP)
    second = other_session.get(SESSIONS).json()["items"]
    assert [item["current"] for item in second] == [True, False]
    assert [item["session_id"] for item in second] == [
        items[1]["session_id"],
        items[0]["session_id"],
    ]


def test_the_session_list_never_shows_a_token_or_its_hash(signed_in, other_session):
    response = signed_in.get(SESSIONS)
    item_keys = {key for item in response.json()["items"] for key in item}
    assert item_keys == {
        "session_id",
        "created_at",
        "last_seen_at",
        "user_agent_class",
        "current",
    }
    for session in (signed_in, other_session):
        assert session.session_token not in response.text
        assert hash_session_token(session.session_token).hex() not in response.text
        assert session.csrf_token not in response.text


def test_the_session_list_holds_only_live_sessions_newest_first(
    signed_in, api_uow, clock, migrator_engine
):
    owner = signed_in.owner
    start = clock.now()
    idle_expired, _ = open_extra_session(api_uow, owner, at=start, step=SEED_STEP)
    clock.advance(timedelta(minutes=25))
    signed_in.get(SESSION)  # keep the signed-in session alive
    abs_expired, _ = open_extra_session(
        api_uow,
        owner,
        at=clock.now(),
        step=SEED_STEP + 1,
        absolute=timedelta(minutes=1),
    )
    revoked, _ = open_extra_session(api_uow, owner, at=clock.now(), step=SEED_STEP + 2)
    with migrator_engine.begin() as conn:
        conn.execute(
            text("UPDATE identity.sessions SET revoked_at = now() WHERE id = :id"),
            {"id": revoked},
        )
    clock.advance(timedelta(minutes=5))
    signed_in.get(SESSION)
    live, _ = open_extra_session(api_uow, owner, at=clock.now(), step=SEED_STEP + 3)
    clock.advance(timedelta(minutes=1))

    # Now idle_expired was last seen 31 minutes ago; abs_expired ran out of absolute
    # time 5 minutes ago; revoked is revoked. All three are unusable and unlisted.
    response = signed_in.get(SESSIONS)
    assert response.status_code == 200
    listed = [item["session_id"] for item in response.json()["items"]]
    assert listed[0] == str(session_id_of(migrator_engine, signed_in))
    assert listed == [listed[0], str(live)]
    for gone in (idle_expired, abs_expired, revoked):
        assert str(gone) not in listed


def test_the_session_list_is_capped_at_one_hundred(
    signed_in, api_uow, clock, migrator_engine
):
    owner = signed_in.owner
    now = clock.now()
    # 101 more sessions, each last seen 10 s earlier than the one before: the signed-in
    # session is the newest, and the two oldest seeded ones fall off the page.
    seeded = [
        open_extra_session(
            api_uow, owner, at=now - timedelta(seconds=10 * (i + 1)), step=SEED_STEP + i
        )[0]
        for i in range(101)
    ]
    response = signed_in.get(SESSIONS)
    assert response.status_code == 200
    items = response.json()["items"]
    assert len(items) == MAX_LISTED
    listed = [item["session_id"] for item in items]
    assert listed[1:] == [str(session_id) for session_id in seeded[:99]]
    assert items[0]["current"] is True
    assert [item["current"] for item in items[1:]] == [False] * 99
    seen = [item["last_seen_at"] for item in items]
    assert seen == sorted(seen, reverse=True)


# --- Revoke all -----------------------------------------------------------------------


def test_revoke_all_keep_current(signed_in, other_session, clock, migrator_engine):
    response = signed_in.post(REVOKE_ALL, json={"keep_current": True})
    assert response.status_code == 204
    assert response.content == b""
    # The caller keeps its cookie.
    assert "set-cookie" not in response.headers

    # The other client now gets 401, and this one 200.
    other = other_session.get(SESSION)
    assert other.status_code == 401
    assert problem(other)["code"] == "unauthenticated"
    assert signed_in.get(SESSION).status_code == 200

    revoked = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    other_id = session_id_of(migrator_engine, other_session)
    mine_id = session_id_of(migrator_engine, signed_in)
    assert revoked[other_id] == clock.now()
    assert revoked[mine_id] is None

    [audit] = audit_of(migrator_engine, "auth.sessions_revoked")
    assert audit._asdict() == {
        "owner_id": signed_in.owner.owner_id,
        "actor": "owner",
        "action": "auth.sessions_revoked",
        "object_type": "identity.session",
        "object_id": None,
        "result": "success",
        "correlation_id": response.headers["X-Correlation-ID"],
        "details": {"count": 1, "keep_current": True},
    }


def test_revoke_all_keeps_the_current_session_by_default(signed_in, other_session):
    assert signed_in.post(REVOKE_ALL, json={}).status_code == 204
    assert other_session.get(SESSION).status_code == 401
    assert signed_in.get(SESSION).status_code == 200


def test_revoke_all_including_current(signed_in, other_session, clock, migrator_engine):
    response = signed_in.post(REVOKE_ALL, json={"keep_current": False})
    assert response.status_code == 204
    assert_cookie_cleared(response)

    # ACC-03: every session fails on its next protected request.
    assert other_session.get(SESSION).status_code == 401
    refused = signed_in.client.get(SESSION, headers=old_cookie(signed_in))
    assert refused.status_code == 401
    assert signed_in.client.cookies.get(SESSION_COOKIE) is None

    assert [row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)] == [
        clock.now(),
        clock.now(),
    ]
    [audit] = audit_of(migrator_engine, "auth.sessions_revoked")
    assert audit.details == {"count": 2, "keep_current": False}


def test_revoke_all_counts_only_sessions_that_were_not_revoked(
    signed_in, api_uow, clock, migrator_engine
):
    owner = signed_in.owner
    now = clock.now()
    first, _ = open_extra_session(api_uow, owner, at=now, step=SEED_STEP)
    second, _ = open_extra_session(api_uow, owner, at=now, step=SEED_STEP + 1)
    earlier, _ = open_extra_session(api_uow, owner, at=now, step=SEED_STEP + 2)
    long_ago = now - timedelta(hours=1)
    with migrator_engine.begin() as conn:
        conn.execute(
            text("UPDATE identity.sessions SET revoked_at = :at WHERE id = :id"),
            {"at": long_ago, "id": earlier},
        )

    response = signed_in.post(REVOKE_ALL, json={"keep_current": True})
    assert response.status_code == 204

    by_id = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    assert by_id[first] == now
    assert by_id[second] == now
    # A session revoked earlier keeps its time, and is not counted.
    assert by_id[earlier] == long_ago
    [audit] = audit_of(migrator_engine, "auth.sessions_revoked")
    assert audit.details == {"count": 2, "keep_current": True}


def test_revoke_all_with_nothing_to_revoke_is_audited_with_count_zero(
    signed_in, migrator_engine
):
    assert signed_in.post(REVOKE_ALL, json={}).status_code == 204
    [audit] = audit_of(migrator_engine, "auth.sessions_revoked")
    assert audit.details == {"count": 0, "keep_current": True}


@pytest.mark.parametrize(
    "body", [{"keep_current": "yes"}, {"keep_current": 1}, {"x": 1}]
)
def test_revoke_all_takes_a_real_boolean_and_no_other_field(
    signed_in, other_session, body
):
    response = signed_in.post(REVOKE_ALL, json=body)
    assert response.status_code == 422
    assert problem(response)["code"] == "validation_failed"
    # Nothing was revoked.
    assert other_session.get(SESSION).status_code == 200


# --- Owners are isolated --------------------------------------------------------------


def test_two_owners_cannot_see_or_revoke_each_others_sessions(
    api_settings, two_owners, clock, migrator_engine
):
    owner_a, owner_b = two_owners
    with two_clients(api_settings, two_owners, clock) as (a, b):
        listed_a = a.get(SESSIONS).json()["items"]
        listed_b = b.get(SESSIONS).json()["items"]
        id_a = session_id_of(migrator_engine, a)
        id_b = session_id_of(migrator_engine, b)
        assert [item["session_id"] for item in listed_a] == [str(id_a)]
        assert [item["session_id"] for item in listed_b] == [str(id_b)]

        # B signs out everywhere, itself included: A is untouched.
        assert b.post(REVOKE_ALL, json={"keep_current": False}).status_code == 204
        assert b.client.get(SESSION, headers=old_cookie(b)).status_code == 401
        assert a.get(SESSION).status_code == 200
        revoked = {
            row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)
        }
        assert revoked[id_a] is None
        assert revoked[id_b] == clock.now()
        [audit] = audit_of(migrator_engine, "auth.sessions_revoked")
        assert audit.owner_id == owner_b.owner_id
        assert audit.details == {"count": 1, "keep_current": False}

        # A signs out: only A's session ends.
        assert a.post(SIGN_OUT).status_code == 204
        assert {row.owner_id for row in rows(migrator_engine, SESSION_ROWS)} == {
            owner_a.owner_id,
            owner_b.owner_id,
        }
        assert all(
            row.revoked_at is not None for row in rows(migrator_engine, SESSION_ROWS)
        )


def test_a_failed_step_up_is_audited_for_its_own_owner(
    api_settings, two_owners, clock, migrator_engine
):
    # The failure is recorded under the caller's principal. Without it the sign-in
    # function would have to guess the owner and, with two, would refuse.
    _, owner_b = two_owners
    with two_clients(api_settings, two_owners, clock) as (_, b):
        clock.advance(TOTP_STEP)
        response = step_up(b, owner_b, clock, password=owner_b.password[::-1])
        assert problem(response) == SIGN_IN_FAILED
        [audit] = audit_of(migrator_engine, "auth.step_up")
        assert (audit.owner_id, audit.result) == (owner_b.owner_id, "failure")


def test_the_session_queries_refuse_a_revoked_session(
    owner, api_uow, migrator_engine, clock
):
    # The gate checks the session first. These queries check again, for a session that
    # another request revoked in between.
    session_id, _ = open_extra_session(api_uow, owner, at=clock.now(), step=SEED_STEP)
    with migrator_engine.begin() as conn:
        conn.execute(REVOKE_ALL_SESSIONS)
    revoked_at = rows(migrator_engine, SESSION_ROWS)[0].revoked_at
    principal = principal_for_tests(owner.owner_id, session_id)

    with api_uow(principal) as unit:
        assert (
            repository.own_session(unit, owner_id=owner.owner_id, session_id=session_id)
            is None
        )
        assert not repository.mark_step_up(
            unit, owner_id=owner.owner_id, session_id=session_id, at=clock.now()
        )
        assert not repository.revoke_session(
            unit, owner_id=owner.owner_id, session_id=session_id, at=clock.now()
        )
        assert (
            repository.live_sessions(
                unit,
                owner_id=owner.owner_id,
                now=clock.now(),
                idle=IDLE,
                limit=MAX_LISTED,
            )
            == []
        )
    # Nothing was changed: the session keeps its revocation time and has no step-up.
    [session] = rows(migrator_engine, SESSION_ROWS)
    assert (session.revoked_at, session.step_up_at) == (revoked_at, None)


def test_the_session_queries_carry_their_own_owner_predicate(
    two_owners, migrator_engine, api_uow, clock
):
    # Row-level security is the first line. Here it is switched off (the migrator has
    # BYPASSRLS) while the unit of work still acts for owner A, so only the explicit
    # `owner_id` predicates of the queries keep B's rows out.
    owner_a, owner_b = two_owners
    unscoped = make_uow_factory(
        migrator_engine, statement_timeout_ms=API_STATEMENT_TIMEOUT_MS
    )
    id_a, _ = open_extra_session(api_uow, owner_a, at=clock.now(), step=SEED_STEP)
    id_b, _ = open_extra_session(api_uow, owner_b, at=clock.now(), step=SEED_STEP)
    principal_a = principal_for_tests(owner_a.owner_id, id_a)

    with unscoped(principal_a) as unit:
        listed = repository.live_sessions(
            unit,
            owner_id=owner_a.owner_id,
            now=clock.now(),
            idle=IDLE,
            limit=MAX_LISTED,
        )
        assert [row.session_id for row in listed] == [id_a]
        assert (
            repository.own_session(unit, owner_id=owner_a.owner_id, session_id=id_b)
            is None
        )
        assert (
            repository.revoke_session(
                unit, owner_id=owner_a.owner_id, session_id=id_b, at=clock.now()
            )
            is False
        )
        assert (
            repository.mark_step_up(
                unit, owner_id=owner_a.owner_id, session_id=id_b, at=clock.now()
            )
            is False
        )
        assert repository.advance_totp_step(
            unit, owner_id=owner_a.owner_id, step=SEED_STEP + 5, expected_version=1
        )
        count = repository.revoke_sessions(
            unit, owner_id=owner_a.owner_id, at=clock.now(), keep=None
        )
        unit.commit()
    assert count == 1
    revoked = {row.id: row.revoked_at for row in rows(migrator_engine, SESSION_ROWS)}
    assert revoked[id_a] == clock.now()
    assert revoked[id_b] is None
    # Owner B's step-up state is as it was: owner A's step moved, B's did not.
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(SEED_STEP + 5,), (SEED_STEP,)]
    assert all(row.step_up_at is None for row in rows(migrator_engine, SESSION_ROWS))


# --- Step-up --------------------------------------------------------------------------


def test_step_up_success_sets_window(signed_in, clock, migrator_engine):
    # The sign-in used the TOTP step of this moment; the next step's code is fresh.
    clock.advance(TOTP_STEP)
    response = step_up(signed_in, signed_in.owner, clock)
    assert response.status_code == 204
    assert response.content == b""

    until = clock.now() + timedelta(minutes=5)
    current = signed_in.get(SESSION)
    assert datetime.fromisoformat(current.json()["step_up_valid_until"]) == until
    [session] = rows(migrator_engine, SESSION_ROWS)
    assert session.step_up_at == clock.now()
    # The step of the code is used up, as a sign-in uses it up.
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(current_step(clock),)]

    [audit] = audit_of(migrator_engine, "auth.step_up")
    assert audit._asdict() == {
        "owner_id": signed_in.owner.owner_id,
        "actor": "owner",
        "action": "auth.step_up",
        "object_type": "identity.session",
        "object_id": session.id,
        "result": "success",
        "correlation_id": response.headers["X-Correlation-ID"],
        "details": {},
    }

    # The window is half open: valid up to, not at, five minutes.
    clock.advance(timedelta(minutes=5) - timedelta(microseconds=1))
    last = signed_in.get(SESSION).json()["step_up_valid_until"]
    assert datetime.fromisoformat(last) == until
    clock.advance(timedelta(microseconds=1))
    assert signed_in.get(SESSION).json()["step_up_valid_until"] is None


def test_step_up_unlocks_what_the_gate_guards(api_settings, owner, clock):
    router = APIRouter()

    @router.post(PROBE, operation_id="postProbeNeedsStepUp")
    def needs_step_up(
        principal: Annotated[Principal, Depends(require_step_up)],
    ) -> dict[str, str]:
        return {"owner_id": str(principal.owner_id)}

    with open_api_client(api_settings, clock, extra_routers=[router]) as client:
        session = as_session(client, owner, sign_in(client, owner, clock))
        refused = session.post(PROBE)
        assert refused.status_code == 401
        assert problem(refused)["code"] == "step_up_required"

        clock.advance(TOTP_STEP)
        assert step_up(session, owner, clock).status_code == 204
        assert session.post(PROBE).status_code == 200

        clock.advance(timedelta(minutes=5))
        assert problem(session.post(PROBE))["code"] == "step_up_required"


@pytest.mark.parametrize("wrong", ["code", "password"])
def test_step_up_wrong_code_is_401_and_counted(
    signed_in, clock, migrator_engine, password_checks, step_writes, *, wrong
):
    # A wrong code and a wrong password are the same failure, in status and in body:
    # the caller cannot tell which half was wrong.
    clock.advance(TOTP_STEP)
    owner = signed_in.owner
    fields = (
        {"totp_code": wrong_totp_code(owner, clock)}
        if wrong == "code"
        else {"password": owner.password[::-1]}
    )
    response = step_up(signed_in, owner, clock, **fields)
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    assert len(password_checks) == 1  # Argon2 ran once, whichever half was wrong
    # A wrong half never reaches the write that uses up a step.
    assert step_writes == []

    # Counted for the throttle, and audited for the owner by the sign-in functions.
    *_, attempt = rows(migrator_engine, ATTEMPT_ROWS)
    assert (attempt.login_hash, attempt.succeeded, attempt.reason) == (
        fingerprint(owner.login),
        False,
        "stepup_failed",
    )
    [audit] = audit_of(migrator_engine, "auth.step_up")
    assert audit._asdict() == {
        "owner_id": owner.owner_id,
        "actor": "system",
        "action": "auth.step_up",
        "object_type": None,
        "object_id": None,
        "result": "failure",
        "correlation_id": response.headers["X-Correlation-ID"],
        "details": {"reason": "stepup_failed"},
    }
    # Nothing changed: no step-up, and the TOTP step is not used up.
    assert rows(migrator_engine, SESSION_ROWS)[0].step_up_at is None
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(current_step(clock) - 1,)]
    assert signed_in.get(SESSION).json()["step_up_valid_until"] is None


def test_a_used_totp_step_cannot_step_up(
    signed_in, clock, migrator_engine, step_writes
):
    # The sign-in used the step of this moment, so its code is a replay. The app
    # refuses it itself; the check in the write is the second line, for races only.
    response = step_up(signed_in, signed_in.owner, clock)
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    assert step_writes == []
    *_, attempt = rows(migrator_engine, ATTEMPT_ROWS)
    assert attempt.reason == "stepup_failed"
    assert rows(migrator_engine, SESSION_ROWS)[0].step_up_at is None

    # The next code works, once.
    clock.advance(TOTP_STEP)
    assert step_up(signed_in, signed_in.owner, clock).status_code == 204
    assert step_writes == [current_step(clock)]
    again = step_up(signed_in, signed_in.owner, clock)
    assert again.status_code == 401
    assert problem(again) == SIGN_IN_FAILED
    assert step_writes == [current_step(clock)]


def test_a_step_up_does_not_lock_the_owner_out(
    signed_in, api_settings, clock, migrator_engine
):
    owner = signed_in.owner
    clock.advance(TOTP_STEP)
    assert step_up(signed_in, owner, clock).status_code == 204

    with open_api_client(api_settings, clock) as other:
        # The step-up used up this step's code, so a TOTP sign-in with it is a replay
        # (one counted failure). The owner is not locked out ...
        replay = sign_in(other, owner, clock)
        assert replay.status_code == 401
        assert problem(replay) == SIGN_IN_FAILED
        # ... a recovery code works at once ...
        by_code = sign_in(other, owner, clock, recovery_code=owner.recovery_codes[0])
        assert by_code.status_code == 200, by_code.text

    with open_api_client(api_settings, clock) as later:
        # ... and so does the next TOTP code, one step later.
        clock.advance(TOTP_STEP)
        assert sign_in(later, owner, clock).status_code == 200


def test_step_up_is_throttled_like_sign_in(
    signed_in, clock, migrator_engine, password_checks
):
    owner = signed_in.owner
    bad = wrong_totp_code(owner, clock)
    for _ in range(6):
        failed = step_up(signed_in, owner, clock, totp_code=bad)
        assert problem(failed) == SIGN_IN_FAILED

    # The seventh attempt: not a wrong code, but 429 with Retry-After, refused before
    # any password check.
    password_checks.clear()
    throttled = step_up(signed_in, owner, clock)
    assert throttled.status_code == 429
    assert throttled.headers["Retry-After"] == "1"
    assert problem(throttled) == THROTTLED
    assert password_checks == []
    assert rows(migrator_engine, SESSION_ROWS)[0].step_up_at is None

    # The sign-in and six counted failures. The refusal is audited, not counted.
    attempts = rows(migrator_engine, ATTEMPT_ROWS)
    assert [a.reason for a in attempts] == ["ok"] + ["stepup_failed"] * 6
    *_, last = rows(migrator_engine, AUDIT_ROWS)
    assert last._asdict() == {
        "owner_id": owner.owner_id,
        "actor": "system",
        "action": "auth.signin",
        "object_type": None,
        "object_id": None,
        "result": "failure",
        "correlation_id": throttled.headers["X-Correlation-ID"],
        "details": {"reason": "throttled"},
    }

    # After the wait, with a fresh code, the same request succeeds.
    clock.advance(TOTP_STEP)
    assert step_up(signed_in, owner, clock).status_code == 204


def test_sign_in_and_step_up_failures_share_one_throttle(
    signed_in, api_settings, clock
):
    owner = signed_in.owner
    with open_api_client(api_settings, clock) as other:
        for _ in range(3):
            failed = sign_in(other, owner, clock, password=owner.password[::-1])
            assert problem(failed) == SIGN_IN_FAILED
    for _ in range(3):
        failed = step_up(signed_in, owner, clock, password=owner.password[::-1])
        assert problem(failed) == SIGN_IN_FAILED

    # Six failures in all, whichever route they came from: both routes wait.
    assert step_up(signed_in, owner, clock).status_code == 429
    with open_api_client(api_settings, clock) as another:
        assert sign_in(another, owner, clock).status_code == 429


def test_step_up_rejects_an_oversized_password_before_argon2(
    signed_in, clock, migrator_engine, password_checks
):
    clock.advance(TOTP_STEP)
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
    for password in ("x" * 1025, "ﷺ" * 57):
        response = step_up(signed_in, signed_in.owner, clock, password=password)
        assert response.status_code == 422
        assert problem(response) == expected
    assert password_checks == []
    # Not a counted failure.
    assert [a.reason for a in rows(migrator_engine, ATTEMPT_ROWS)] == ["ok"]
    assert audit_of(migrator_engine, "auth.step_up") == []


@pytest.mark.parametrize(
    "body",
    [
        {"password": "x"},
        {"totp_code": "123456"},
        {"password": "x", "totp_code": "12345"},
        {"password": "x", "recovery_code": "aaaa-bbbb-cccc"},
        {"password": "x", "totp_code": "123456", "owner_id": "x"},
    ],
    ids=["no-code", "no-password", "short-code", "recovery-code", "extra-field"],
)
def test_step_up_validates_its_body_without_counting_a_failure(
    signed_in, migrator_engine, body
):
    response = signed_in.post(STEP_UP, json=body)
    assert response.status_code == 422
    assert problem(response)["code"] == "validation_failed"
    assert [a.reason for a in rows(migrator_engine, ATTEMPT_ROWS)] == ["ok"]


def test_a_step_up_for_a_session_revoked_meanwhile_changes_nothing(
    signed_in, clock, migrator_engine, monkeypatch
):
    clock.advance(TOTP_STEP)

    def revoking_verify(stored_hash: str, pw: str) -> bool:
        # Another request revokes the session while this one hashes the password.
        with migrator_engine.begin() as conn:
            conn.execute(REVOKE_ALL_SESSIONS)
        return verify_password(stored_hash, pw)

    monkeypatch.setattr(commands, "verify_password", revoking_verify)
    response = step_up(signed_in, signed_in.owner, clock)
    assert response.status_code == 401
    assert problem(response)["code"] == "unauthenticated"
    # The write is all or nothing: the TOTP step is not used up, and no step-up or
    # audit row exists.
    assert rows(migrator_engine, SESSION_ROWS)[0].step_up_at is None
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(current_step(clock) - 1,)]
    assert audit_of(migrator_engine, "auth.step_up") == []


def test_a_replay_that_only_the_database_sees_is_the_same_failure(
    signed_in, clock, migrator_engine, monkeypatch
):
    # Two requests with one code race: the second read the owner before the first
    # committed. Simulate it with a stale read, so only the atomic step check of the
    # write (`totp_last_step < step`) can refuse it.
    real_read = repository.own_credentials

    def stale_read(unit, owner_id):
        found = real_read(unit, owner_id)
        assert found is not None
        return dataclasses.replace(found, totp_last_step=0)

    monkeypatch.setattr(repository, "own_credentials", stale_read)
    # The code of the step the sign-in used: the stale read lets the app accept it.
    response = step_up(signed_in, signed_in.owner, clock)
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    *_, attempt = rows(migrator_engine, ATTEMPT_ROWS)
    assert attempt.reason == "stepup_failed"
    assert rows(migrator_engine, SESSION_ROWS)[0].step_up_at is None
    assert [a.result for a in audit_of(migrator_engine, "auth.step_up")] == ["failure"]


def test_a_step_up_passes_the_credential_version_it_checked(
    signed_in, clock, migrator_engine, monkeypatch
):
    # An owner whose credentials changed several times: the step-up writes only if it
    # hands the write the version it read with the credentials.
    with migrator_engine.begin() as conn:
        conn.execute(text("UPDATE identity.owners SET version = 5"))
    versions: list[int] = []
    real = repository.advance_totp_step

    def spy(unit, *, owner_id, step, expected_version):
        versions.append(expected_version)
        return real(
            unit, owner_id=owner_id, step=step, expected_version=expected_version
        )

    monkeypatch.setattr(repository, "advance_totp_step", spy)
    clock.advance(TOTP_STEP)
    assert step_up(signed_in, signed_in.owner, clock).status_code == 204
    assert versions == [5]


def test_a_step_up_that_straddles_a_credential_change_fails(
    signed_in, clock, migrator_engine, monkeypatch
):
    # The step-up checked the password and code, then a credential change committed
    # before its write. The step is fresh, so only the version guard of the write
    # refuses it: the same failure as a wrong code.
    real = repository.advance_totp_step

    def change_then_write(unit, *, owner_id, step, expected_version):
        with migrator_engine.begin() as conn:
            give_up_on_locks(conn)
            conn.execute(text("UPDATE identity.owners SET version = version + 1"))
        return real(
            unit, owner_id=owner_id, step=step, expected_version=expected_version
        )

    monkeypatch.setattr(repository, "advance_totp_step", change_then_write)
    clock.advance(TOTP_STEP)
    response = step_up(signed_in, signed_in.owner, clock)
    assert response.status_code == 401
    assert problem(response) == SIGN_IN_FAILED
    *_, attempt = rows(migrator_engine, ATTEMPT_ROWS)
    assert attempt.reason == "stepup_failed"
    assert rows(migrator_engine, SESSION_ROWS)[0].step_up_at is None
    # The step stays unused: the refused write changed nothing.
    assert rows(migrator_engine, TOTP_LAST_STEP) == [(current_step(clock) - 1,)]
    assert [a.result for a in audit_of(migrator_engine, "auth.step_up")] == ["failure"]


# --- Every route is behind the gate ---------------------------------------------------

ROUTES: list[tuple[str, str, dict[str, Any] | None]] = [
    ("GET", SESSION, None),
    ("POST", SIGN_OUT, None),
    ("GET", SESSIONS, None),
    ("POST", REVOKE_ALL, {"keep_current": False}),
    ("POST", STEP_UP, {"password": "x", "totp_code": "123456"}),
]
ROUTE_IDS = ["session", "sign-out", "sessions", "revoke-all", "step-up"]
POSTS = [route for route in ROUTES if route[0] == "POST"]
POST_IDS = [i for route, i in zip(ROUTES, ROUTE_IDS, strict=True) if route[0] == "POST"]


@pytest.mark.parametrize(("method", "path", "body"), ROUTES, ids=ROUTE_IDS)
def test_every_session_route_needs_a_session(api_client, method, path, body):
    response = api_client.request(method, path, json=body)
    assert response.status_code == 401
    assert problem(response)["code"] == "unauthenticated"
    assert "set-cookie" not in response.headers


@pytest.mark.parametrize(("method", "path", "body"), ROUTES, ids=ROUTE_IDS)
def test_every_session_route_refuses_a_bad_token(api_client, method, path, body):
    forged = {"Cookie": f"{SESSION_COOKIE}={new_session_token()}"}
    response = api_client.request(method, path, json=body, headers=forged)
    assert response.status_code == 401


@pytest.mark.parametrize(("method", "path", "body"), POSTS, ids=POST_IDS)
def test_every_unsafe_session_route_needs_origin_and_csrf(
    signed_in, method, path, body
):
    no_csrf = signed_in.client.request(method, path, json=body)
    assert no_csrf.status_code == 403
    assert problem(no_csrf)["code"] == "csrf_failed"
    wrong_origin = signed_in.request(
        method, path, json=body, headers={"Origin": "https://evil.test"}
    )
    assert wrong_origin.status_code == 403
    assert problem(wrong_origin)["code"] == "origin_mismatch"
    wrong_csrf = signed_in.request(
        method,
        path,
        json=body,
        headers={CSRF_HEADER: csrf_token_for("x" * 43, CSRF_KEY)},
    )
    assert wrong_csrf.status_code == 403
    # None of them ran: the session still stands.
    assert signed_in.get(SESSION).status_code == 200


# --- Nothing leaks --------------------------------------------------------------------


def test_no_secret_reaches_the_audit_trail_a_log_or_a_response(
    signed_in, other_session, clock, migrator_engine, logged
):
    owner = signed_in.owner
    clock.advance(TOTP_STEP)
    good_code = totp_code(owner, clock)
    bad_code = wrong_totp_code(owner, clock)
    wrong = owner.password[::-1]
    responses = [
        signed_in.get(SESSION),
        signed_in.get(SESSIONS),
        step_up(signed_in, owner, clock, password=wrong, totp_code=bad_code),
        step_up(signed_in, owner, clock, totp_code=good_code),
        signed_in.post(REVOKE_ALL, json={"keep_current": True}),
        signed_in.post(SIGN_OUT),
    ]
    assert [r.status_code for r in responses] == [200, 200, 401, 204, 204, 204]

    credentials = [owner.password, wrong, good_code, bad_code]
    secrets_ = list(credentials)
    for session in (signed_in, other_session):
        secrets_ += [
            session.session_token,
            session.csrf_token,
            hash_session_token(session.session_token).hex(),
        ]
    audit_text = repr(rows(migrator_engine, AUDIT_ROWS))
    log_text = logged()
    assert log_text  # the JSON handler and the capture saw the requests
    for secret in secrets_:
        assert secret not in audit_text
        assert secret not in log_text
    for response in responses[2:]:
        for secret in credentials:
            assert secret not in response.text

    # The details of every audit row are a fixed shape of labels and counts.
    shapes: dict[str, set[frozenset[str]]] = {}
    for row in rows(migrator_engine, AUDIT_ROWS):
        shapes.setdefault(row.action, set()).add(frozenset(row.details))
    assert shapes["auth.signout"] == {frozenset()}
    assert shapes["auth.step_up"] == {frozenset(), frozenset({"reason"})}
    assert shapes["auth.sessions_revoked"] == {frozenset({"count", "keep_current"})}
