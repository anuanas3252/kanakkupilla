"""Every route of the API app is behind the gate, or is on the allowlist (Task 21;
SR-03, SR-05, SEC-06).

The inventory comes from `route_inventory`, which walks the app with FastAPI's
`iter_route_contexts` and refuses any route that is not an `APIRoute`: the gate is a
FastAPI dependency, so a plain Starlette route would answer with no Origin check, no
session, and no CSRF check.

Each test sends one request to every route of one kind, with a random UUID for every
path parameter and `{}` for the body of an unsafe method. The gate must answer before
the route reads that body, so a 422 where a 401 or 403 is expected is a finding too.
The tests that need a session share one, which is safe only because the gate refuses
each of those requests before the route runs. `test_refused_requests_change_nothing`
checks that claim.
"""

from typing import Any, cast

import pytest
from fastapi import APIRouter, FastAPI
from sqlalchemy import Engine, text
from starlette.requests import Request
from starlette.responses import PlainTextResponse

from kanakku.platform.security.csrf import CSRF_HEADER
from kanakku.platform.web.gate import PUBLIC_ROUTES
from tests.integration.api.inventory import (
    gated_routes,
    refusals,
    route_inventory,
    send,
    unsafe_routes,
)
from tests.integration.api_clients import ORIGIN, SIGN_IN, SignedIn, open_api_client

EVIL_ORIGIN = "https://evil.test"
SESSION = "/api/v1/auth/session"
CONFIRM = "/api/v1/auth/totp/enrolments/{enrolment_id}/confirm"

# What the refused requests must leave alone. `last_seen_at` is left out: the gate
# touches it before it checks CSRF (Task 17), and that is the one write it may make.
IDENTITY_STATE = {
    "owners": "SELECT * FROM identity.owners ORDER BY id",
    "recovery_codes": "SELECT * FROM identity.recovery_codes ORDER BY id",
    "sessions": (
        "SELECT id, owner_id, token_hash, created_at, absolute_expires_at, revoked_at,"
        " step_up_at, user_agent_class FROM identity.sessions ORDER BY id"
    ),
    "totp_enrolments": "SELECT * FROM identity.totp_enrolments ORDER BY id",
    "signin_attempts": "SELECT * FROM identity.signin_attempts ORDER BY id",
    "audit_events": "SELECT id FROM audit.events ORDER BY id",
}


def identity_state(engine: Engine) -> dict[str, list[tuple[Any, ...]]]:
    with engine.connect() as conn:
        return {
            name: [tuple(row) for row in conn.execute(text(statement))]
            for name, statement in IDENTITY_STATE.items()
        }


def with_csrf(signed_in: SignedIn, *, origin: str) -> dict[str, str]:
    return {"Origin": origin, CSRF_HEADER: signed_in.csrf_token}


# --- The inventory itself -------------------------------------------------------------


def test_the_inventory_finds_the_routes_of_included_routers(api_client):
    inventory = route_inventory(api_client.app)
    # An included router's routes are not in `app.routes`, and its prefix is not in
    # `scope["route"].path`. The inventory has both, and the parameterised template.
    assert {SESSION, CONFIRM} <= {route.template for route in inventory}
    assert {route.key for route in inventory} >= PUBLIC_ROUTES
    assert len(gated_routes(inventory)) > 1


def test_the_inventory_refuses_a_route_that_is_not_an_api_route(api_settings, clock):
    # A plain Starlette route in a gated router gets none of the router's dependencies.
    router = APIRouter()

    async def plain(request: Request) -> PlainTextResponse:
        return PlainTextResponse("open")

    router.add_route("/api/v1/plain", plain, methods=["GET"])

    with open_api_client(api_settings, clock, extra_routers=[router]) as client:
        # The route is open: no cookie, no CSRF header, and the gate never ran.
        assert client.get("/api/v1/plain").status_code == 200
        with pytest.raises(AssertionError, match="/api/v1/plain"):
            route_inventory(cast(FastAPI, client.app))


# --- The gate, route by route ---------------------------------------------------------


def test_every_non_public_route_requires_session(api_client):
    routes = gated_routes(route_inventory(api_client.app))
    assert not api_client.cookies  # nobody is signed in
    failures = refusals(
        api_client, routes, {"Origin": ORIGIN}, status=401, code="unauthenticated"
    )
    assert not failures, failures


def test_every_unsafe_route_requires_csrf(signed_in):
    client = signed_in.client
    routes = unsafe_routes(gated_routes(route_inventory(client.app)))
    assert client.cookies  # a valid session cookie, and no CSRF header below
    failures = refusals(
        client, routes, {"Origin": ORIGIN}, status=403, code="csrf_failed"
    )
    assert not failures, failures


def test_every_unsafe_route_requires_origin(signed_in):
    client = signed_in.client
    routes = unsafe_routes(route_inventory(client.app))
    # Sign-in is public, and it still needs the Origin.
    assert ("POST", SIGN_IN) in {route.key for route in routes}
    failures = refusals(
        client,
        routes,
        with_csrf(signed_in, origin=EVIL_ORIGIN),
        status=403,
        code="origin_mismatch",
    )
    assert not failures, failures


def test_refused_requests_change_nothing(signed_in, migrator_engine):
    # The CSRF and Origin tests share one session across every unsafe route, including
    # sign-out, revoke-all, step-up, and the password and TOTP routes. That is safe
    # only if the gate refuses each request before the route runs.
    client = signed_in.client
    routes = unsafe_routes(route_inventory(client.app))
    before = identity_state(migrator_engine)
    assert before["sessions"]
    assert before["owners"]

    failures = [
        *refusals(
            client,
            unsafe_routes(gated_routes(routes)),
            {"Origin": ORIGIN},
            status=403,
            code="csrf_failed",
        ),
        *refusals(
            client,
            routes,
            with_csrf(signed_in, origin=EVIL_ORIGIN),
            status=403,
            code="origin_mismatch",
        ),
    ]

    assert not failures, failures
    assert identity_state(migrator_engine) == before
    # The session is alive: nothing signed it out.
    assert signed_in.get(SESSION).status_code == 200


def test_public_routes_match_allowlist(api_client):
    answered = {
        route.key
        for route in route_inventory(api_client.app)
        if send(api_client, route, {"Origin": ORIGIN}).status_code != 401
    }
    assert answered == PUBLIC_ROUTES
