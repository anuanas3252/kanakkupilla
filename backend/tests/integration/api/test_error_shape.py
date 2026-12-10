"""Every error the API sends is a safe problem document (Task 21; AD-18, SR-31).

One signed-in client collects the error responses of the kinds a browser can cause:
the gate's refusals on every route, a validation error, an unknown path, a wrong
method, maintenance mode, and an exception that escapes a route. Each must be
`application/problem+json`, hold only the keys AD-18 allows, repeat the correlation ID
of its header, and show no trace, no driver or ORM name, no SQL, and no file path.

The throwaway route raises `RuntimeError("SELECT secret FROM x")`. Its text must not
reach the response. The client is built with `raise_server_exceptions=False`, so the
test sees the 500 that a browser would.
"""

from collections.abc import Iterator
from typing import NamedTuple

import pytest
from fastapi import APIRouter
from httpx2 import Response

from kanakku.platform.security.csrf import CSRF_HEADER
from kanakku.platform.security.session import SESSION_COOKIE
from tests.integration.api.inventory import (
    gated_routes,
    route_inventory,
    send,
    unsafe_routes,
    without_cookies,
)
from tests.integration.api_clients import (
    ORIGIN,
    SIGN_IN,
    SignedIn,
    open_api_client,
    totp_code,
)

BOOM = "/api/v1/probe/boom"
BOOM_MESSAGE = "SELECT secret FROM x"
EVIL_ORIGIN = "https://evil.test"
STEP_UP = "/api/v1/auth/step-up"
ALLOWED_KEYS = {"type", "title", "status", "code", "detail", "correlation_id", "errors"}
FORBIDDEN_TEXT = ("Traceback", "psycopg", "sqlalchemy", "SELECT", "/home/")


class ErrorCase(NamedTuple):
    label: str
    response: Response
    status: int
    code: str


@pytest.fixture
def boom_session(api_settings, owner, clock) -> Iterator[SignedIn]:
    """A signed-in client of an app with one extra route that raises."""
    router = APIRouter()

    @router.get(BOOM, operation_id="getBoom")
    def boom() -> None:
        raise RuntimeError(BOOM_MESSAGE)

    with open_api_client(
        api_settings, clock, extra_routers=[router], raise_server_exceptions=False
    ) as client:
        response = client.post(
            SIGN_IN,
            json={
                "login": owner.login,
                "password": owner.password,
                "totp_code": totp_code(owner, clock),
            },
        )
        assert response.status_code == 200, response.text
        yield SignedIn(
            client=client,
            owner=owner,
            csrf_token=response.json()["csrf_token"],
            session_token=client.cookies[SESSION_COOKIE],
        )


@pytest.fixture
def error_cases(boom_session, set_maintenance) -> Iterator[list[ErrorCase]]:
    """The error responses to check. Maintenance mode is on for the last of them."""
    session = boom_session
    client = session.client
    inventory = route_inventory(client.app)
    cases: list[ErrorCase] = []

    def add(label: str, response: Response, status: int, code: str) -> None:
        cases.append(ErrorCase(label, response, status, code))

    def add_each(prefix: str, routes, headers, status: int, code: str) -> None:
        for route in routes:
            response = send(client, route, headers)
            add(f"{prefix} {route.label}", response, status, code)

    # The gate's refusals, on every route that has one.
    with without_cookies(client):
        add_each(
            "no session:",
            gated_routes(inventory),
            {"Origin": ORIGIN},
            401,
            "unauthenticated",
        )
    add_each(
        "no CSRF header:",
        unsafe_routes(gated_routes(inventory)),
        {"Origin": ORIGIN},
        403,
        "csrf_failed",
    )
    add_each(
        "foreign origin:",
        unsafe_routes(inventory),
        {"Origin": EVIL_ORIGIN, CSRF_HEADER: session.csrf_token},
        403,
        "origin_mismatch",
    )

    # A validation error. The input looks like SQL, and must not come back.
    invalid = {
        "login": BOOM_MESSAGE,
        "password": BOOM_MESSAGE,
        "totp_code": BOOM_MESSAGE,
    }
    add("invalid sign-in", client.post(SIGN_IN, json=invalid), 422, "validation_failed")
    add("invalid step-up", session.post(STEP_UP, json={}), 422, "validation_failed")
    # The router answers these before the gate runs.
    add("unknown path", client.get("/api/v1/auth/nothing"), 404, "not_found")
    add("slash variant", client.get("/api/v1/auth/session/"), 404, "not_found")
    add(
        "wrong method",
        client.delete("/api/v1/auth/session"),
        405,
        "method_not_allowed",
    )
    # An exception that escapes a route.
    add("unexpected", session.get(BOOM), 500, "unexpected")

    set_maintenance(True, BOOM_MESSAGE)
    try:
        add("maintenance", session.post(STEP_UP, json={}), 503, "unavailable")
        yield cases
    finally:
        set_maintenance(False)


def test_error_bodies_are_safe(error_cases):
    failures: list[str] = []
    for case in error_cases:
        response = case.response
        if response.status_code != case.status:
            failures.append(f"{case.label}: {response.status_code}, not {case.status}")
            continue
        body = response.json()
        problems = []
        if response.headers["content-type"] != "application/problem+json":
            problems.append(f"content type {response.headers['content-type']}")
        if not set(body) <= ALLOWED_KEYS:
            problems.append(f"keys {sorted(set(body) - ALLOWED_KEYS)}")
        problems.extend(
            f"text {fragment!r}"
            for fragment in (*FORBIDDEN_TEXT, BOOM_MESSAGE)
            if fragment in response.text
        )
        if body.get("code") != case.code:
            problems.append(f"code {body.get('code')!r}")
        if body.get("type") != f"/problems/{case.code}":
            problems.append(f"type {body.get('type')!r}")
        if body.get("status") != case.status:
            problems.append(f"body status {body.get('status')!r}")
        if body.get("correlation_id") != response.headers.get("X-Correlation-ID"):
            problems.append("correlation ID differs from the header")
        if case.status == 503 and response.headers.get("Retry-After") != "60":
            problems.append("no Retry-After: 60")
        if problems:
            failures.append(f"{case.label}: {'; '.join(problems)}")
    assert not failures, failures


def test_the_error_cases_cover_every_kind(error_cases):
    # A guard against a vacuous pass: the responses checked above came in many kinds.
    kinds = {(case.status, case.code) for case in error_cases}
    assert kinds == {
        (401, "unauthenticated"),
        (403, "csrf_failed"),
        (403, "origin_mismatch"),
        (404, "not_found"),
        (405, "method_not_allowed"),
        (422, "validation_failed"),
        (500, "unexpected"),
        (503, "unavailable"),
    }
