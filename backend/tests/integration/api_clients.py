"""Clients of the real API app for integration tests (Task 18, ruling G6).

`open_api_client` builds the app with `build_app`, as uvicorn does, on the worker's
database as `kanakku_api`. The client talks to `https://kanakku.test`, the test
`KANAKKU_PUBLIC_ORIGIN`, sends that `Origin` on every request, and keeps cookies.
`SignedIn` is a client after a real sign-in: its unsafe calls also send the session's
`X-CSRF-Token`.
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Final

import pyotp
from fastapi import APIRouter
from httpx2 import Response
from starlette.testclient import TestClient

from kanakku.entrypoints.api import build_app
from kanakku.kernel.clock import Clock
from kanakku.platform.config import Settings
from kanakku.platform.security.csrf import CSRF_HEADER
from tests.factories.identity import SeededOwner
from tests.logging_state import preserved_logging

ORIGIN: Final = "https://kanakku.test"
SIGN_IN: Final = "/api/v1/auth/sign-in"
# The app key of the tests, version 1 of the ring: the `sealer` fixture and
# `api_settings` both use it, so the app opens what `seed_owner` sealed.
TEST_APP_KEY: Final = b"\x01" * 32


def totp_code(owner: SeededOwner, clock: Clock) -> str:
    """The owner's TOTP code at the clock's time."""
    return pyotp.TOTP(owner.totp_secret).at(clock.now())


@contextmanager
def open_api_client(
    settings: Settings,
    clock: Clock,
    *,
    extra_routers: Sequence[APIRouter] = (),
    raise_server_exceptions: bool = True,
) -> Iterator[TestClient]:
    """A client of `build_app(settings, clock=clock, extra_routers=...)`.

    By default an exception that escapes a route reaches the test, as with any
    `TestClient`. With `raise_server_exceptions=False` the client returns the 500
    response the app sends, which is what a browser would see.

    The app's logging set-up is undone and its engine disposed afterwards.
    """
    with preserved_logging():
        app = build_app(settings, clock=clock, extra_routers=extra_routers)
        try:
            with TestClient(
                app,
                base_url=ORIGIN,
                headers={"Origin": ORIGIN},
                raise_server_exceptions=raise_server_exceptions,
            ) as client:
                yield client
        finally:
            app.state.engine.dispose()


@dataclass(frozen=True, slots=True)
class SignedIn:
    """A client with a session from a real sign-in, and that session's secrets."""

    client: TestClient
    owner: SeededOwner
    csrf_token: str = field(repr=False)
    session_token: str = field(repr=False)

    def unsafe_headers(self) -> dict[str, str]:
        return {"Origin": ORIGIN, CSRF_HEADER: self.csrf_token}

    def request(self, method: str, url: str, **kwargs: Any) -> Response:
        """Send a request. An unsafe one carries the Origin and the CSRF token."""
        headers = dict(kwargs.pop("headers", None) or {})
        if method.upper() not in {"GET", "HEAD", "OPTIONS"}:
            headers = {**self.unsafe_headers(), **headers}
        return self.client.request(method, url, headers=headers, **kwargs)

    def get(self, url: str, **kwargs: Any) -> Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs: Any) -> Response:
        return self.request("POST", url, **kwargs)
