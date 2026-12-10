"""The API entry point's wiring (Task 18). These tests need no database.

The settings point at a port where nothing listens, so the only route that touches the
database, `GET /health/ready`, answers 503 at once. The app key and the database
password are made at run time, so no test literal looks like a secret.
"""

import base64
import json
import logging
import logging.config
import secrets
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest
import uvicorn.config
from fastapi import APIRouter, FastAPI
from pydantic import SecretStr
from starlette.testclient import TestClient

from kanakku.entrypoints import api
from kanakku.kernel.clock import FixedClock
from kanakku.modules.identity.deps import IdentityDeps
from kanakku.platform.config import ConfigError, Settings
from kanakku.platform.security.crypto import derive_key
from kanakku.platform.web.gate import GateConfig
from tests.logging_state import SERVER_LOGGERS, preserved_logging

ORIGIN = "https://kanakku.test"
BACKEND = Path(__file__).resolve().parents[3]
ALEMBIC_DIR = BACKEND / "alembic"
APP_KEY = bytes(range(32))
NOWHERE_PORT = 1


def make_settings(tmp_path: Path, **overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "environment": "test",
        "public_origin": ORIGIN,
        "db_host": "127.0.0.1",
        "db_port": NOWHERE_PORT,
        "db_user": "kanakku_api",
        "db_password": SecretStr(secrets.token_urlsafe(16)),
        "app_encryption_key": SecretStr(f"1:{base64.b64encode(APP_KEY).decode()}"),
        "alembic_dir": ALEMBIC_DIR,
        "_secrets_dir": tmp_path,
    }
    values.update(overrides)
    return Settings(**values)


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """`build_app` configures logging for the process. Put it back after each test."""
    with preserved_logging():
        yield


@pytest.fixture
def build(tmp_path: Path) -> Iterator[Callable[..., FastAPI]]:
    """Build apps with test settings, and dispose of their engines afterwards."""
    apps: list[FastAPI] = []

    def build_app(**kwargs: Any) -> FastAPI:
        settings = kwargs.pop("settings", None) or make_settings(tmp_path)
        app = api.build_app(settings, **kwargs)
        apps.append(app)
        return app

    yield build_app
    for app in apps:
        app.state.engine.dispose()


def test_build_app_requires_the_app_key(tmp_path):
    settings = make_settings(tmp_path, app_encryption_key=None)
    with pytest.raises(ConfigError, match="app_encryption_key is required"):
        api.build_app(settings)


def test_the_gate_and_sign_in_share_keys_settings_and_clock(build):
    clock = FixedClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC))
    app = build(clock=clock)
    gate, identity = app.state.gate, app.state.identity
    assert isinstance(gate, GateConfig)
    assert isinstance(identity, IdentityDeps)
    assert gate.csrf_key == identity.csrf_key == derive_key(APP_KEY, b"csrf")
    assert identity.fingerprint_key == derive_key(APP_KEY, b"login-fingerprint")
    assert identity.fingerprint_key != identity.csrf_key
    assert gate.public_origin == ORIGIN
    assert gate.clock is clock and identity.clock is clock
    assert gate.uow is identity.uow
    assert gate.session_idle == identity.session_idle == timedelta(minutes=30)
    assert identity.session_absolute == timedelta(hours=12)
    assert identity.sealer.master_key() == APP_KEY


def test_session_lifetimes_come_from_the_settings(build, tmp_path):
    settings = make_settings(
        tmp_path, session_idle_minutes=15, session_absolute_hours=2
    )
    app = build(settings=settings)
    assert app.state.gate.session_idle == timedelta(minutes=15)
    assert app.state.identity.session_idle == timedelta(minutes=15)
    assert app.state.identity.session_absolute == timedelta(hours=2)


def test_the_clock_defaults_to_the_system_clock(build):
    before = datetime.now(UTC)
    now = build().state.identity.clock.now()
    assert before <= now <= datetime.now(UTC)


def test_the_engine_is_the_api_pool_with_a_connect_timeout(build):
    engine = build().state.engine
    assert engine.url.username == "kanakku_api"
    assert engine.url.port == NOWHERE_PORT
    assert engine.url.query["connect_timeout"] == "3"
    assert engine.pool.size() == 10
    # The password never shows in the URL's text.
    assert "***" in repr(engine.url)


def test_build_app_reads_the_settings_when_none_are_given(monkeypatch, tmp_path):
    settings = make_settings(tmp_path)
    monkeypatch.setattr(api, "load_settings", lambda: settings)
    app = api.build_app()
    try:
        assert app.state.gate.public_origin == ORIGIN
    finally:
        app.state.engine.dispose()


def test_the_routes_and_their_operation_ids(build):
    paths = build().openapi()["paths"]
    assert {
        (path, method, operation["operationId"])
        for path, item in paths.items()
        for method, operation in item.items()
    } == {
        ("/api/v1/auth/sign-in", "post", "signIn"),
        ("/api/v1/auth/session", "get", "getSession"),
        ("/api/v1/auth/sign-out", "post", "signOut"),
        ("/api/v1/auth/sessions", "get", "listSessions"),
        ("/api/v1/auth/sessions/revoke-all", "post", "revokeAllSessions"),
        ("/api/v1/auth/step-up", "post", "stepUp"),
        ("/api/v1/auth/password", "post", "changePassword"),
        ("/api/v1/auth/recovery-codes", "post", "regenerateRecoveryCodes"),
        ("/api/v1/auth/totp/enrolments", "post", "startTotpEnrolment"),
        (
            "/api/v1/auth/totp/enrolments/{enrolment_id}/confirm",
            "post",
            "confirmTotpEnrolment",
        ),
        ("/health/live", "get", "getHealthLive"),
        ("/health/ready", "get", "getHealthReady"),
    }


@pytest.mark.parametrize(
    ("method", "path", "status"),
    [
        ("GET", "/api/v1/auth/session", 204),
        ("POST", "/api/v1/auth/sign-out", 204),
        ("GET", "/api/v1/auth/sessions", 200),
        ("POST", "/api/v1/auth/sessions/revoke-all", 204),
        ("POST", "/api/v1/auth/step-up", 204),
    ],
)
def test_the_session_routes_document_their_success_and_problem_responses(
    build, method, path, status
):
    operation = build().openapi()["paths"][path][method.lower()]
    if method == "GET" and path.endswith("/session"):
        status = 200
    assert {str(status), "401", "422", "503"} <= set(operation["responses"])
    if path.endswith("step-up"):
        assert "429" in operation["responses"]


def test_sign_in_documents_the_problem_responses(build):
    responses = build().openapi()["paths"]["/api/v1/auth/sign-in"]["post"]["responses"]
    assert {"200", "401", "422", "429", "503"} <= set(responses)


def test_the_health_routes_are_outside_the_gated_routers(build):
    # A route behind the gate documents the problem responses; the health routes
    # document only their own.
    paths = build().openapi()["paths"]
    assert set(paths["/health/ready"]["get"]["responses"]) == {"200", "503"}
    assert set(paths["/health/live"]["get"]["responses"]) == {"200"}


def test_readiness_is_public_and_not_gated(build):
    # No Origin, no cookie: a gated route would answer 401. The database is down.
    response = TestClient(build(), base_url=ORIGIN).get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": False, "migrations": False},
    }


def test_liveness_is_public(build):
    response = TestClient(build(), base_url=ORIGIN).get("/health/live")
    assert response.status_code == 200


def test_sign_in_is_behind_the_gate(build):
    # The gate checks Origin before anything else, so no database is needed here.
    client = TestClient(build(), base_url=ORIGIN)
    response = client.post(
        "/api/v1/auth/sign-in",
        json={"login": "owner", "password": "x", "totp_code": "123456"},
        headers={"Origin": "https://evil.test"},
    )
    assert response.status_code == 403
    assert response.json()["code"] == "origin_mismatch"


def test_extra_routers_are_behind_the_gate(build):
    router = APIRouter()

    @router.get("/api/v1/probe", operation_id="getProbe")
    def probe() -> dict[str, str]:
        return {"probe": "open"}

    response = TestClient(build(extra_routers=[router]), base_url=ORIGIN).get(
        "/api/v1/probe"
    )
    assert response.status_code == 401
    assert response.json()["code"] == "unauthenticated"


CONFIRM_TEMPLATE = "/api/v1/auth/totp/enrolments/{enrolment_id}/confirm"
CREDENTIAL_ROUTES = [
    ("/api/v1/auth/password", 204),
    ("/api/v1/auth/recovery-codes", 200),
    ("/api/v1/auth/totp/enrolments", 201),
    (CONFIRM_TEMPLATE, 204),
]


@pytest.mark.parametrize(("path", "status"), CREDENTIAL_ROUTES)
def test_the_credential_routes_document_their_success_and_problem_responses(
    build, path, status
):
    operation = build().openapi()["paths"][path]["post"]
    assert {str(status), "401", "422", "503"} <= set(operation["responses"])
    if path == CONFIRM_TEMPLATE:
        assert {"404", "409", "429"} <= set(operation["responses"])


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/v1/auth/session"),
        ("POST", "/api/v1/auth/sign-out"),
        ("GET", "/api/v1/auth/sessions"),
        ("POST", "/api/v1/auth/sessions/revoke-all"),
        ("POST", "/api/v1/auth/step-up"),
        ("POST", "/api/v1/auth/password"),
        ("POST", "/api/v1/auth/recovery-codes"),
        ("POST", "/api/v1/auth/totp/enrolments"),
        ("POST", f"/api/v1/auth/totp/enrolments/{UUID(int=7)}/confirm"),
    ],
)
def test_the_session_routes_are_behind_the_gate(build, method, path):
    # No cookie, so the gate answers 401 before any route code or database call; with
    # the wrong Origin, an unsafe method gets 403 first.
    client = TestClient(build(), base_url=ORIGIN)
    refused = client.request(method, path, headers={"Origin": ORIGIN})
    assert refused.status_code == 401
    assert refused.json()["code"] == "unauthenticated"
    if method == "POST":
        wrong = client.request(method, path, headers={"Origin": "https://evil.test"})
        assert wrong.status_code == 403


def test_slash_variants_of_sign_in_are_not_found(build):
    client = TestClient(build(), base_url=ORIGIN)
    response = client.post(
        "/api/v1/auth/sign-in/", headers={"Origin": ORIGIN}, follow_redirects=False
    )
    assert response.status_code == 404
    assert "location" not in response.headers


def test_server_logs_reach_the_json_handler(build, capsys):
    # uvicorn's default config gives its loggers their own plain-text handlers and
    # turns propagation off. `build_app` runs after it, and takes them back.
    logging.config.dictConfig(uvicorn.config.LOGGING_CONFIG)
    build()
    for name in SERVER_LOGGERS:
        assert logging.getLogger(name).handlers == []
        assert logging.getLogger(name).propagate is True
    capsys.readouterr()

    access = logging.getLogger("uvicorn.access")
    access.info(
        '%s - "%s %s HTTP/%s" %d', "203.0.113.9", "GET", "/x?code=135790", "1.1", 200
    )
    logging.getLogger("uvicorn.error").warning("Invalid HTTP request received.")
    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert [(line["logger"], line["service"]) for line in lines] == [
        ("uvicorn.access", "api"),
        ("uvicorn.error", "api"),
    ]
    # The formatter never interpolates the arguments: no address, path or query.
    text = json.dumps(lines)
    assert "203.0.113.9" not in text and "135790" not in text
