"""The gate checks that run before any session lookup: Origin, the public-route
allowlist, and maintenance on public routes (SR-03, SR-05).

These need no database: every request here is decided before `resolve_session`, and the
unit-of-work factory fails the test if the gate opens one. The session, CSRF, and
maintenance checks of signed-in requests run against the real database in
`tests/integration/platform/test_gate.py`.
"""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import APIRouter, Depends
from starlette.testclient import TestClient

from kanakku.kernel.clock import FixedClock
from kanakku.platform.db.uow import UnitOfWork
from kanakku.platform.security.crypto import derive_key
from kanakku.platform.security.principal import Principal
from kanakku.platform.security.session import SESSION_COOKIE
from kanakku.platform.web.app import create_app
from kanakku.platform.web.gate import (
    MAINTENANCE_EXEMPT,
    PUBLIC_ROUTES,
    SAFE_METHODS,
    GateConfig,
    security_gate,
)

ORIGIN = "https://kanakku.test"
SIGN_IN = "/api/v1/auth/sign-in"
CSRF_KEY = derive_key(b"\x01" * 32, b"csrf")
UNAUTHENTICATED = {
    "type": "/problems/unauthenticated",
    "title": "Authentication required",
    "status": 401,
    "code": "unauthenticated",
}


def no_database(principal: Principal | None) -> UnitOfWork:
    pytest.fail("the gate opened a unit of work")


def gate_config(*, maintenance: bool = False) -> GateConfig:
    return GateConfig(
        public_origin=ORIGIN,
        csrf_key=CSRF_KEY,
        session_idle=timedelta(minutes=30),
        uow=no_database,
        clock=FixedClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC)),
        maintenance=lambda: maintenance,
    )


def auth_router() -> APIRouter:
    router = APIRouter(prefix="/api/v1/auth")

    @router.post("/sign-in", operation_id="signInStub")
    def sign_in() -> dict[str, str]:
        return {"signed_in": "stub"}

    return router


def build(config: GateConfig, *routers: APIRouter) -> TestClient:
    app = create_app(
        service="test",
        routers=list(routers) or [auth_router()],
        dependencies=[Depends(security_gate)],
    )
    app.state.gate = config
    return TestClient(app, base_url=ORIGIN)


def body(response) -> dict[str, object]:
    problem: dict[str, object] = response.json()
    problem.pop("correlation_id")
    return problem


def test_allowlists_are_exactly_the_specified_routes():
    assert (
        frozenset(
            {
                ("POST", "/api/v1/auth/sign-in"),
                ("GET", "/health/live"),
                ("GET", "/health/ready"),
            }
        )
        == PUBLIC_ROUTES
    )
    assert frozenset({("POST", "/api/v1/auth/sign-out")}) == MAINTENANCE_EXEMPT
    assert frozenset({"GET", "HEAD", "OPTIONS"}) == SAFE_METHODS


def test_public_route_passes_with_the_exact_origin():
    response = build(gate_config()).post(SIGN_IN, headers={"Origin": ORIGIN})
    assert response.status_code == 200
    assert response.json() == {"signed_in": "stub"}


@pytest.mark.parametrize(
    "origin",
    [
        "https://kanakku.test/",
        "https://KANAKKU.test",
        "HTTPS://kanakku.test",
        "https://kanakku.test:443",
        "https://kanakku.test:8443",
        " https://kanakku.test",
        "https://kanakku.test ",
        "https://kanakku.testx",
        "https://evil.kanakku.test",
        "https://kanakku.test.evil.com",
        "https://kanakku.localhost.evil.com",
        "http://kanakku.test",
        "null",
        "",
        "https://kanakku.test, https://kanakku.test",
    ],
)
def test_public_route_rejects_every_other_origin(origin):
    response = build(gate_config()).post(SIGN_IN, headers={"Origin": origin})
    assert response.status_code == 403
    assert body(response) == {
        "type": "/problems/origin_mismatch",
        "title": "Forbidden",
        "status": 403,
        "code": "origin_mismatch",
    }


def test_public_route_rejects_a_repeated_origin_header():
    client = build(gate_config())
    response = client.post(
        SIGN_IN, headers=[("Origin", ORIGIN), ("Origin", "https://evil.example")]
    )
    assert response.status_code == 403
    assert response.json()["code"] == "origin_mismatch"
    response = client.post(SIGN_IN, headers=[("Origin", ORIGIN), ("Origin", ORIGIN)])
    assert response.status_code == 403


def test_public_route_rejects_a_missing_origin():
    response = build(gate_config()).post(SIGN_IN)
    assert response.status_code == 403
    assert response.json()["code"] == "origin_mismatch"


def test_origin_is_checked_before_maintenance():
    response = build(gate_config(maintenance=True)).post(
        SIGN_IN, headers={"Origin": "https://evil.example"}
    )
    assert response.status_code == 403


def test_maintenance_blocks_the_public_sign_in():
    response = build(gate_config(maintenance=True)).post(
        SIGN_IN, headers={"Origin": ORIGIN}
    )
    assert response.status_code == 503
    assert response.headers["Retry-After"] == "60"
    assert response.json()["code"] == "unavailable"


def test_public_template_under_another_prefix_is_not_public():
    # The relative template equals the public one, but the route is served elsewhere.
    app_router = APIRouter(prefix="/admin")
    app_router.include_router(auth_router())
    client = build(gate_config(), app_router)
    response = client.post(f"/admin{SIGN_IN}", headers={"Origin": ORIGIN})
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


def test_public_route_stays_public_under_a_root_path():
    # Behind a proxy that sets the ASGI root_path, the router matches the path without
    # it, and so must the gate.
    app = build(gate_config()).app
    client = TestClient(app, base_url=ORIGIN, root_path="/kp")
    response = client.post(f"/kp{SIGN_IN}", headers={"Origin": ORIGIN})
    assert response.status_code == 200
    response = client.post(f"/kp/admin{SIGN_IN}", headers={"Origin": ORIGIN})
    assert response.status_code == 404


def test_public_route_matches_the_method_too():
    router = APIRouter(prefix="/api/v1/auth")

    @router.put("/sign-in", operation_id="putSignInStub")
    def put_sign_in() -> dict[str, str]:
        return {"put": "stub"}

    response = build(gate_config(), router).put(SIGN_IN, headers={"Origin": ORIGIN})
    assert response.status_code == 401


def test_public_is_decided_by_template_not_by_url():
    # The URL is the public one, but the route that serves it is a template.
    router = APIRouter(prefix="/api/v1/auth")

    @router.post("/{action}", operation_id="postAuthAction")
    def post_action(action: str) -> dict[str, str]:
        return {"action": action}

    response = build(gate_config(), router).post(SIGN_IN, headers={"Origin": ORIGIN})
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


@pytest.mark.parametrize("path", [f"{SIGN_IN}/", f"/{SIGN_IN}", f"{SIGN_IN}x"])
def test_path_variants_never_reach_the_public_route(path):
    response = build(gate_config()).post(
        path, headers={"Origin": ORIGIN}, follow_redirects=False
    )
    # A slash variant is redirected and the rest are unknown: no handler runs.
    assert response.status_code in {307, 404}


def test_non_public_route_without_cookie_is_unauthenticated_before_any_lookup():
    router = APIRouter()

    @router.get("/api/v1/probe", operation_id="getProbe")
    def probe() -> dict[str, str]:
        return {"probe": "ok"}

    client = build(gate_config(), router)
    response = client.get("/api/v1/probe")
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED
    client.cookies.set(SESSION_COOKIE, "not-a-token")
    response = client.get("/api/v1/probe")
    assert response.status_code == 401
    assert body(response) == UNAUTHENTICATED


def test_health_routes_stay_outside_the_gate():
    response = build(gate_config()).get("/health/live")
    assert response.status_code == 200


def test_gate_without_config_fails_closed():
    app = create_app(
        service="test",
        routers=[auth_router()],
        dependencies=[Depends(security_gate)],
    )
    client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
    response = client.post(SIGN_IN, headers={"Origin": ORIGIN})
    assert response.status_code == 500


def test_gate_config_refuses_unsafe_values():
    config = gate_config()
    with pytest.raises(ValueError, match="public_origin must not be empty"):
        replace(config, public_origin="")
    with pytest.raises(ValueError, match="csrf key must be at least 32 bytes"):
        replace(config, csrf_key=b"short")
    with pytest.raises(ValueError, match="session_idle must be at least one second"):
        replace(config, session_idle=timedelta(0))


def test_gate_config_repr_hides_the_csrf_key():
    assert CSRF_KEY.hex() not in repr(gate_config())
    assert repr(CSRF_KEY) not in repr(gate_config())
