"""Schemathesis fuzzes every operation of the API, in-process (Task 22; CON-08).

The schema is `app.openapi()` of the real app on the test database. Schemathesis sends
each generated request straight to the ASGI app, with no socket, so the run reaches
nothing but the test stack. Every operation gets at most 50 examples, valid and invalid
ones together, and every response must pass two checks:

- `not_a_server_error`: no 5xx, and no exception that escapes the app (it becomes the
  500 that a client would see);
- `response_schema_conformance`: the body matches the schema documented for its status,
  so a problem response must have the problem shape.

The run is deterministic: the seed is fixed, and Hypothesis keeps no example database.
The same code sends the same requests in every run. To look at other requests, change
`FUZZ_SEED` for a while.

Each example gets a session of its own. A route that signs itself out (`signOut`, or
`revokeAllSessions` with `keep_current: false`) or changes a credential
(`changePassword`, the TOTP routes) then cannot stop the next example. The session is
a row of `identity.sessions` that the migrator inserts (ruling G5). It is sent with the
session cookie, the CSRF token and the `Origin` of a real client. A sign-in per example
would cost two Argon2 runs and a TOTP step, and `changePassword` would lock the next
sign-in out. The tests at the end check that such a session works like the one a
sign-in makes. Hypothesis draws whether the session has a recent step-up, so the
credential routes are reached and refused both ways.

The clock moves 16 minutes before each example. That ages the failed attempts of the
earlier examples out of the 15-minute throttle window, so a wrong password reaches
Argon2 in the 40th example as in the first, and no example is answered with a 429 only
because of the ones before it.
"""

import copy
from collections import Counter
from collections.abc import Iterator
from datetime import timedelta
from typing import Any, Final, cast

import pytest
import schemathesis
from fastapi import FastAPI
from hypothesis import HealthCheck, given, seed, settings
from hypothesis import strategies as st
from schemathesis import Case, GenerationMode
from schemathesis.checks import not_a_server_error, response_schema_conformance
from schemathesis.schemas import APIOperation
from schemathesis.specs.openapi.schemas import OpenApiSchema
from sqlalchemy import Engine, text
from starlette.testclient import TestClient

from kanakku.entrypoints.api import build_app
from kanakku.entrypoints.export_openapi import offline_settings
from kanakku.kernel.clock import FixedClock
from kanakku.kernel.ids import new_id
from kanakku.modules.identity.domain.throttle import THROTTLE_WINDOW
from kanakku.platform.config import Settings
from kanakku.platform.security.csrf import CSRF_HEADER, csrf_token_for
from kanakku.platform.security.session import (
    SESSION_COOKIE,
    hash_session_token,
    new_session_token,
)
from kanakku.platform.web.gate import PUBLIC_ROUTES
from tests.factories.identity import SeededOwner
from tests.integration.api_clients import ORIGIN, open_api_client
from tests.logging_state import preserved_logging

MAX_EXAMPLES: Final = 50
FUZZ_SEED: Final = 20261211
HTTP_METHODS: Final = frozenset(
    {"get", "put", "post", "delete", "options", "head", "patch"}
)
# After this long, the failed attempts of the earlier examples no longer count.
EXAMPLE_STEP: Final = THROTTLE_WINDOW + timedelta(minutes=1)
# What the gate answers when it refuses a request. The route never ran.
GATE_REFUSALS: Final = frozenset({401, 403})

INSERT_SESSION: Final = text(
    "INSERT INTO identity.sessions (id, owner_id, token_hash, created_at, last_seen_at,"
    " absolute_expires_at, step_up_at, user_agent_class)"
    " VALUES (:id, :owner_id, :token_hash, :at, :at, :expires, :step_up_at, 'other')"
)


def operation_ids(document: dict[str, Any]) -> list[str]:
    return sorted(
        operation["operationId"]
        for item in document["paths"].values()
        for method, operation in item.items()
        if method in HTTP_METHODS
    )


def offline_operation_ids() -> list[str]:
    """The operation ids, for the test ids. The app is built without a database."""
    with preserved_logging():
        app = build_app(offline_settings())
        try:
            return operation_ids(app.openapi())
        finally:
            app.state.engine.dispose()


OPERATION_IDS: Final = offline_operation_ids()


class FuzzSessions:
    """Opens a session for each example, after it moves the clock on."""

    def __init__(
        self,
        *,
        engine: Engine,
        owner: SeededOwner,
        clock: FixedClock,
        settings: Settings,
        csrf_key: bytes,
    ) -> None:
        self._engine = engine
        self._owner = owner
        self._clock = clock
        self._lifetime = timedelta(hours=settings.session_absolute_hours)
        self._csrf_key = csrf_key

    def open(self, *, stepped_up: bool) -> tuple[dict[str, str], dict[str, str]]:
        """Move the clock past the throttle window of the earlier examples, then insert
        a session. Return the headers and the cookies of a client that holds it.

        The clock moves first, so a failing example, which Hypothesis repeats while it
        shrinks, still starts after the failures of the ones before it.
        """
        self._clock.advance(EXAMPLE_STEP)
        token = new_session_token()
        now = self._clock.now()
        with self._engine.begin() as conn:
            conn.execute(
                INSERT_SESSION,
                {
                    "id": new_id(),
                    "owner_id": self._owner.owner_id,
                    "token_hash": hash_session_token(token),
                    "at": now,
                    "expires": now + self._lifetime,
                    "step_up_at": now if stepped_up else None,
                },
            )
        headers = {"Origin": ORIGIN, CSRF_HEADER: csrf_token_for(token, self._csrf_key)}
        return headers, {SESSION_COOKIE: token}


@pytest.fixture
def client(api_settings: Settings, clock: FixedClock) -> Iterator[TestClient]:
    """The app on the test database. A 500 is a response, not an exception."""
    with open_api_client(api_settings, clock, raise_server_exceptions=False) as client:
        yield client


@pytest.fixture
def sessions(
    client: TestClient,
    api_settings: Settings,
    clock: FixedClock,
    owner: SeededOwner,
    migrator_engine: Engine,
) -> FuzzSessions:
    return FuzzSessions(
        engine=migrator_engine,
        owner=owner,
        clock=clock,
        settings=api_settings,
        csrf_key=cast(FastAPI, client.app).state.gate.csrf_key,
    )


def load_schema(app: FastAPI) -> OpenApiSchema:
    """The schema of `app.openapi()`, with requests sent in-process to `app`."""
    # Schemathesis edits the dictionary it is given, and FastAPI caches this one.
    schema = schemathesis.openapi.from_dict(copy.deepcopy(app.openapi()))
    schema.config.update(base_url=ORIGIN)
    schema.app = app
    # An exception that escapes a route becomes the 500 a client would see, and
    # `not_a_server_error` reports it with the request that caused it.
    schema.raise_app_exceptions = False
    return schema


def strategy_for(
    operation: APIOperation[Any, Any, Any, Any],
) -> st.SearchStrategy[Case[Any]]:
    """Valid and invalid requests. An operation with no input has no invalid request."""
    valid = operation.as_strategy(generation_mode=GenerationMode.POSITIVE)
    takes_input = bool(
        operation.body
        or operation.query
        or operation.path_parameters
        or operation.headers
        or operation.cookies
    )
    if not takes_input:
        return valid
    invalid = operation.as_strategy(generation_mode=GenerationMode.NEGATIVE)
    return st.one_of(valid, invalid)


@pytest.mark.parametrize("operation_id", OPERATION_IDS)
def test_api_fuzz(
    operation_id: str, client: TestClient, sessions: FuzzSessions
) -> None:
    schema = load_schema(cast(FastAPI, client.app))
    operation = schema.find_operation_by_id(operation_id)
    answers: Counter[int] = Counter()

    @seed(FUZZ_SEED)
    @settings(
        max_examples=MAX_EXAMPLES,
        database=None,
        deadline=None,
        # Building a request from a big schema can be slow on a busy machine.
        suppress_health_check=[HealthCheck.too_slow],
    )
    @given(case=strategy_for(operation), stepped_up=st.booleans())
    def fuzz(case: Case[Any], stepped_up: bool) -> None:
        headers, cookies = sessions.open(stepped_up=stepped_up)
        response = case.call(headers=headers, cookies=cookies)
        case.validate_response(
            response,
            checks=[not_a_server_error, response_schema_conformance],
            headers=headers,
        )
        answers[response.status_code] += 1

    fuzz()

    # With a session, the CSRF token and the Origin, a route that is not public must
    # answer with something other than 401 or 403 at least once. Otherwise the run
    # tested the gate and nothing else.
    if (operation.method.upper(), operation.path) not in PUBLIC_ROUTES:
        assert set(answers) - GATE_REFUSALS, dict(answers)


def test_fuzz_covers_every_operation(client: TestClient) -> None:
    # The test ids come from the app built without a database. The requests go to the
    # app on the test database. Both must hold the same operations.
    assert operation_ids(cast(FastAPI, client.app).openapi()) == OPERATION_IDS


@pytest.mark.parametrize("stepped_up", [False, True])
def test_fuzz_session_is_accepted_like_a_sign_in(
    client: TestClient, sessions: FuzzSessions, stepped_up: bool
) -> None:
    headers, cookies = sessions.open(stepped_up=stepped_up)
    cookie = {"Cookie": f"{SESSION_COOKIE}={cookies[SESSION_COOKIE]}"}
    session = client.get("/api/v1/auth/session", headers=cookie)
    assert session.status_code == 200
    body = session.json()
    assert body["csrf_token"] == headers[CSRF_HEADER]
    assert (body["step_up_valid_until"] is not None) is stepped_up
    # The same headers and cookie authorise an unsafe request. It ends the session.
    sign_out = client.post("/api/v1/auth/sign-out", headers={**headers, **cookie})
    assert sign_out.status_code == 204
    assert client.get("/api/v1/auth/session", headers=cookie).status_code == 401
