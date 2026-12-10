"""The security gate against the real database, as kanakku_api (SR-01, SR-03, SR-05).

Sessions are opened with `identity.open_session`, as sign-in (Task 18) will open
them, and the gate resolves them with `identity.resolve_session`. Time comes only from
the `clock` fixture, so a test moves it with `clock.advance`.
"""

import hashlib
import logging
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Any
from uuid import UUID

import pytest
from fastapi import APIRouter, Depends, Request
from sqlalchemy import Engine, text
from starlette.testclient import TestClient

from kanakku.kernel.clock import FixedClock
from kanakku.kernel.ids import new_id
from kanakku.platform.db.uow import UnitOfWork, UowFactory
from kanakku.platform.security.crypto import Sealer, derive_key
from kanakku.platform.security.csrf import CSRF_HEADER, csrf_token_for
from kanakku.platform.security.principal import Principal
from kanakku.platform.security.session import (
    SESSION_COOKIE,
    hash_session_token,
    new_session_token,
)
from kanakku.platform.web.app import create_app
from kanakku.platform.web.dependencies import current_principal, require_step_up
from kanakku.platform.web.gate import GateConfig, maintenance_flag, security_gate
from tests.factories.identity import SeededOwner, seed_owner
from tests.factories.principals import principal_for_tests

ORIGIN = "https://kanakku.test"
PROBE = "/api/v1/probe"
STEP_UP_PROBE = "/api/v1/probe/step-up"
SIGN_IN = "/api/v1/auth/sign-in"
SIGN_OUT = "/api/v1/auth/sign-out"
CSRF_KEY = derive_key(b"\x01" * 32, b"csrf")
IDLE = timedelta(minutes=30)
ABSOLUTE = timedelta(hours=12)
TICK = timedelta(microseconds=1)
TOTP_STEP_SECONDS = 30
LOGIN_HASH = hashlib.sha256(b"owner").digest()

UNAUTHENTICATED = {
    "type": "/problems/unauthenticated",
    "title": "Authentication required",
    "status": 401,
    "code": "unauthenticated",
}
CSRF_FAILED = {
    "type": "/problems/csrf_failed",
    "title": "Forbidden",
    "status": 403,
    "code": "csrf_failed",
}
ORIGIN_MISMATCH = {
    "type": "/problems/origin_mismatch",
    "title": "Forbidden",
    "status": 403,
    "code": "origin_mismatch",
}

OPEN_SESSION = text(
    "SELECT identity.open_session(:session_id, :owner_id, :token_hash, :at,"
    " CAST(:absolute_expires_at AS timestamptz), :totp_step, :recovery_code_id,"
    " :user_agent_class, :attempt_id, :login_hash, :audit_id, :correlation_id,"
    " :expected_version)"
)
SESSION_ROW = text("SELECT last_seen_at FROM identity.sessions WHERE id = :id")
SET_STEP_UP = text("UPDATE identity.sessions SET step_up_at = :at WHERE id = :id")
REVOKE = text("UPDATE identity.sessions SET revoked_at = :at WHERE id = :id")


@dataclass(frozen=True, slots=True)
class OpenedSession:
    session_id: UUID
    owner_id: UUID
    token: str

    @property
    def csrf_token(self) -> str:
        return csrf_token_for(self.token, CSRF_KEY)

    @property
    def principal(self) -> Principal:
        return principal_for_tests(self.owner_id, self.session_id)


class CountingUow:
    """The api unit-of-work factory, counting how often the gate opens a unit."""

    def __init__(self, inner: UowFactory) -> None:
        self.inner = inner
        self.calls = 0

    def __call__(self, principal: Principal | None) -> UnitOfWork:
        self.calls += 1
        return self.inner(principal)


def open_session(
    api_uow: UowFactory,
    owner_id: UUID,
    *,
    at: datetime,
    absolute: timedelta = ABSOLUTE,
    step_offset: int = 0,
) -> OpenedSession:
    """Open a session as sign-in does: kanakku_api calls identity.open_session."""
    token = new_session_token()
    session_id = new_id()
    params: dict[str, Any] = {
        "session_id": session_id,
        "owner_id": owner_id,
        "token_hash": hash_session_token(token),
        "at": at,
        "absolute_expires_at": at + absolute,
        "totp_step": int(at.timestamp()) // TOTP_STEP_SECONDS + step_offset,
        "recovery_code_id": None,
        "user_agent_class": "desktop",
        "attempt_id": new_id(),
        "login_hash": LOGIN_HASH,
        "audit_id": new_id(),
        "correlation_id": str(new_id()),
        # No test here changes a credential, so the owner keeps its first version.
        "expected_version": 1,
    }
    with api_uow(None) as unit:
        unit.session.execute(OPEN_SESSION, params)
        unit.commit()
    return OpenedSession(session_id=session_id, owner_id=owner_id, token=token)


def write_as_owner(api_uow: UowFactory, opened: OpenedSession, statement, **params):
    """Change the session as the API does: kanakku_api, under the owner's principal."""
    with api_uow(opened.principal) as unit:
        unit.session.execute(statement, {"id": opened.session_id, **params})
        unit.commit()


def probe_router() -> APIRouter:
    router = APIRouter()

    @router.get(PROBE, operation_id="getProbe")
    def get_probe(
        request: Request, principal: Annotated[Principal, Depends(current_principal)]
    ) -> dict[str, str | None]:
        step_up_at = request.state.step_up_at
        return {
            "owner_id": str(principal.owner_id),
            "session_id": str(principal.session_id),
            "token_sha256": hash_session_token(request.state.session_token).hex(),
            "step_up_at": None if step_up_at is None else step_up_at.isoformat(),
        }

    @router.post(PROBE, operation_id="postProbe")
    def post_probe(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> dict[str, str]:
        return {"owner_id": str(principal.owner_id)}

    @router.get(STEP_UP_PROBE, operation_id="getStepUpProbe")
    def get_step_up_probe(
        principal: Annotated[Principal, Depends(require_step_up)],
    ) -> dict[str, str]:
        return {"owner_id": str(principal.owner_id)}

    # Stubs; the real routes arrive in Tasks 18 and 19.
    @router.post(SIGN_IN, operation_id="signInStub")
    def sign_in() -> dict[str, str]:
        return {"signed_in": "stub"}

    @router.post(SIGN_OUT, operation_id="signOutStub")
    def sign_out(
        principal: Annotated[Principal, Depends(current_principal)],
    ) -> dict[str, str]:
        return {"signed_out": "stub"}

    return router


@pytest.fixture
def owner(migrator_engine: Engine, sealer: Sealer) -> SeededOwner:
    return seed_owner(migrator_engine, sealer)


@pytest.fixture
def opened(api_uow: UowFactory, owner: SeededOwner, clock: FixedClock) -> OpenedSession:
    return open_session(api_uow, owner.owner_id, at=clock.now())


@pytest.fixture
def gate_uow(api_uow: UowFactory) -> CountingUow:
    return CountingUow(api_uow)


@pytest.fixture
def client(gate_uow: CountingUow, clock: FixedClock) -> Iterator[TestClient]:
    app = create_app(
        service="test",
        routers=[probe_router()],
        dependencies=[Depends(security_gate)],
    )
    app.state.gate = GateConfig(
        public_origin=ORIGIN,
        csrf_key=CSRF_KEY,
        session_idle=IDLE,
        uow=gate_uow,
        clock=clock,
        maintenance=maintenance_flag(gate_uow.inner),
    )
    with TestClient(app, base_url=ORIGIN) as test_client:
        yield test_client


@pytest.fixture
def signed_client(client: TestClient, opened: OpenedSession) -> TestClient:
    client.cookies.set(SESSION_COOKIE, opened.token)
    return client


def unsafe_headers(opened: OpenedSession, **extra: str) -> dict[str, str]:
    return {"Origin": ORIGIN, CSRF_HEADER: opened.csrf_token, **extra}


def body(response) -> dict[str, Any]:
    problem: dict[str, Any] = response.json()
    assert problem.pop("correlation_id") == response.headers["X-Correlation-ID"]
    return problem


def last_seen_at(migrator_engine: Engine, opened: OpenedSession) -> datetime:
    with migrator_engine.connect() as conn:
        seen: datetime = conn.scalar(SESSION_ROW, {"id": opened.session_id})
    return seen


# --- Session -------------------------------------------------------------------------


def test_gate_requires_session(client):
    response = client.get(PROBE)
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


def test_gate_accepts_valid_session(signed_client, owner, opened):
    response = signed_client.get(PROBE)
    assert response.status_code == 200
    assert response.json() == {
        "owner_id": str(owner.owner_id),
        "session_id": str(opened.session_id),
        "token_sha256": hash_session_token(opened.token).hex(),
        "step_up_at": None,
    }


def test_gate_touch_is_committed_and_keeps_the_session_alive(
    signed_client, clock, migrator_engine, opened
):
    for _ in range(3):
        clock.advance(timedelta(minutes=29))
        assert signed_client.get(PROBE).status_code == 200
        assert last_seen_at(migrator_engine, opened) == clock.now()


def test_gate_rejects_session_after_idle_gap(signed_client, clock):
    clock.advance(timedelta(minutes=31))
    response = signed_client.get(PROBE)
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


def test_gate_idle_limit_is_exclusive(signed_client, clock, opened):
    clock.advance(IDLE - TICK)
    assert signed_client.get(PROBE).status_code == 200
    # The touch above restarted the idle time; now jump exactly one idle period.
    clock.advance(IDLE)
    assert signed_client.get(PROBE).status_code == 401


def test_gate_refuses_session_past_absolute_expiry(
    client, api_uow, owner, clock, migrator_engine
):
    short = open_session(
        api_uow, owner.owner_id, at=clock.now(), absolute=timedelta(minutes=40)
    )
    client.cookies.set(SESSION_COOKIE, short.token)
    clock.advance(timedelta(minutes=29))
    assert client.get(PROBE).status_code == 200
    # Only 11 minutes idle, but the absolute expiry has come.
    clock.advance(timedelta(minutes=11))
    response = client.get(PROBE)
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED
    assert last_seen_at(migrator_engine, short) == clock.now() - timedelta(minutes=11)


def test_gate_refuses_revoked_session(signed_client, api_uow, clock, opened):
    assert signed_client.get(PROBE).status_code == 200
    write_as_owner(api_uow, opened, REVOKE, at=clock.now())
    response = signed_client.get(PROBE)
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


def test_gate_refuses_unknown_token_after_one_lookup(client, gate_uow):
    client.cookies.set(SESSION_COOKIE, new_session_token())
    response = client.get(PROBE)
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED
    assert gate_uow.calls == 1


MALFORMED_COOKIES = {
    "empty": b"",
    "short": b"A" * 42,
    "long": b"A" * 44,
    "oversized": b"A" * 4000,
    "padded": b"A" * 42 + b"=",
    "standard_base64": b"A" * 42 + b"+",
    "latin1": "é".encode("latin-1") * 43,
    "control": b"A" * 42 + b"\x7f",
}


@pytest.mark.parametrize("value", MALFORMED_COOKIES.values(), ids=MALFORMED_COOKIES)
def test_gate_refuses_malformed_cookie_without_lookup(client, gate_uow, value):
    cookie = SESSION_COOKIE.encode("ascii") + b"=" + value
    response = client.get(PROBE, headers={"Cookie": cookie})
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED
    assert gate_uow.calls == 0


def test_gate_ignores_cookies_of_other_names(client, opened):
    client.cookies.set("kp_session", opened.token)
    client.cookies.set("__Secure-kp_session", opened.token)
    response = client.get(PROBE)
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


# --- Step-up -------------------------------------------------------------------------


def test_step_up_lasts_five_minutes(signed_client, api_uow, clock, opened):
    response = signed_client.get(STEP_UP_PROBE)
    assert response.status_code == 401
    assert response.json()["code"] == "step_up_required"

    stepped_up_at = clock.now()
    write_as_owner(api_uow, opened, SET_STEP_UP, at=stepped_up_at)
    assert signed_client.get(STEP_UP_PROBE).status_code == 200
    assert signed_client.get(PROBE).json()["step_up_at"] == stepped_up_at.isoformat()

    clock.advance(timedelta(minutes=5) - TICK)
    assert signed_client.get(STEP_UP_PROBE).status_code == 200
    clock.advance(TICK)
    response = signed_client.get(STEP_UP_PROBE)
    assert response.status_code == 401
    assert response.json()["code"] == "step_up_required"


# --- CSRF ----------------------------------------------------------------------------


def test_gate_requires_csrf_on_unsafe(signed_client, opened):
    missing = signed_client.post(PROBE, headers={"Origin": ORIGIN})
    wrong = signed_client.post(
        PROBE, headers=unsafe_headers(opened, **{CSRF_HEADER: "x"})
    )
    assert missing.status_code == wrong.status_code == 403
    assert body(missing) == body(wrong) == CSRF_FAILED
    assert signed_client.post(PROBE, headers=unsafe_headers(opened)).status_code == 200


def test_gate_refuses_another_sessions_csrf_token(
    signed_client, api_uow, owner, clock, opened
):
    other = open_session(api_uow, owner.owner_id, at=clock.now(), step_offset=1)
    response = signed_client.post(
        PROBE, headers=unsafe_headers(opened, **{CSRF_HEADER: other.csrf_token})
    )
    assert response.status_code == 403
    assert body(response) == CSRF_FAILED


def test_gate_refuses_csrf_token_under_another_key(signed_client, opened):
    other_key_token = csrf_token_for(opened.token, derive_key(b"\x02" * 32, b"csrf"))
    response = signed_client.post(
        PROBE, headers=unsafe_headers(opened, **{CSRF_HEADER: other_key_token})
    )
    assert response.status_code == 403
    assert body(response) == CSRF_FAILED


def test_gate_safe_methods_need_neither_origin_nor_csrf(signed_client):
    response = signed_client.get(PROBE, headers={"Origin": "https://evil.example"})
    assert response.status_code == 200


def test_gate_checks_the_session_before_csrf(client, opened):
    response = client.post(PROBE, headers=unsafe_headers(opened))
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


# --- Origin --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "origin",
    [
        None,
        "null",
        "https://kanakku.test.evil.com",
        "https://kanakku.localhost.evil.com",
        "http://kanakku.test",
    ],
)
def test_gate_rejects_origin_variants(signed_client, opened, origin):
    headers = {CSRF_HEADER: opened.csrf_token}
    if origin is not None:
        headers["Origin"] = origin
    response = signed_client.post(PROBE, headers=headers)
    assert response.status_code == 403
    assert body(response) == ORIGIN_MISMATCH


def test_gate_checks_origin_before_the_session(client, gate_uow):
    response = client.post(PROBE, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert body(response) == ORIGIN_MISMATCH
    assert gate_uow.calls == 0


def test_gate_public_route_still_checks_origin(client):
    response = client.post(SIGN_IN, headers={"Origin": "https://evil.example"})
    assert response.status_code == 403
    assert body(response) == ORIGIN_MISMATCH
    assert client.post(SIGN_IN).status_code == 403
    # With the right Origin, the public route needs no session and no CSRF header.
    response = client.post(SIGN_IN, headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"signed_in": "stub"}


# --- Maintenance ---------------------------------------------------------------------


def test_gate_maintenance_blocks_writes_not_reads(
    signed_client, set_maintenance, opened
):
    set_maintenance(True, "restoring a backup")
    response = signed_client.post(PROBE, headers=unsafe_headers(opened))
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"
    assert body(response) == {
        "type": "/problems/unavailable",
        "title": "Service unavailable",
        "status": 503,
        "code": "unavailable",
    }
    assert signed_client.get(PROBE).status_code == 200

    set_maintenance(False)
    assert signed_client.post(PROBE, headers=unsafe_headers(opened)).status_code == 200


def test_gate_maintenance_comes_after_session_and_csrf(
    client, signed_client, set_maintenance, opened
):
    set_maintenance(True)
    response = signed_client.post(PROBE, headers={"Origin": ORIGIN})
    assert response.status_code == 403
    assert body(response) == CSRF_FAILED
    signed_client.cookies.clear()
    response = signed_client.post(PROBE, headers=unsafe_headers(opened))
    assert response.status_code == 401


def test_gate_maintenance_exempts_sign_out_only(signed_client, set_maintenance, opened):
    set_maintenance(True)
    response = signed_client.post(SIGN_OUT, headers=unsafe_headers(opened))
    assert response.status_code == 200
    assert response.json() == {"signed_out": "stub"}
    # The exemption is from maintenance only: sign-out still needs CSRF and Origin.
    response = signed_client.post(SIGN_OUT, headers={"Origin": ORIGIN})
    assert response.status_code == 403
    assert body(response) == CSRF_FAILED
    response = signed_client.post(
        SIGN_OUT, headers=unsafe_headers(opened, Origin="https://evil.example")
    )
    assert body(response) == ORIGIN_MISMATCH


def test_gate_maintenance_blocks_public_sign_in(client, set_maintenance):
    set_maintenance(True)
    response = client.post(SIGN_IN, headers={"Origin": ORIGIN})
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"


# --- Secrets stay out of every output ------------------------------------------------


def test_gate_never_echoes_tokens(signed_client, opened, caplog, clock):
    caplog.set_level(logging.DEBUG)
    secrets_ = (opened.token, opened.csrf_token)
    responses = [
        signed_client.get(PROBE),
        signed_client.post(PROBE, headers=unsafe_headers(opened)),
        signed_client.post(PROBE, headers={"Origin": ORIGIN, CSRF_HEADER: "x"}),
        signed_client.post(PROBE, headers={"Origin": "https://evil.example"}),
    ]
    clock.advance(timedelta(hours=1))
    responses.append(signed_client.get(PROBE))
    for response in responses:
        rendered = response.text + repr(response.headers.multi_items())
        for secret in secrets_:
            assert secret not in rendered
    for record in caplog.records:
        rendered = repr(record.__dict__) + record.getMessage()
        for secret in secrets_:
            assert secret not in rendered
