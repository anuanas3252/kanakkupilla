"""The route inventory of the API app, for the gate tests (Task 21; SR-03, SR-05).

`route_inventory` lists every (method, template) the app serves. It walks the app with
`fastapi.routing.iter_route_contexts` and uses nothing else, for two reasons:

- FastAPI 0.166 keeps an included router's routes out of `app.routes`, and its prefix
  out of `scope["route"].path`. `iter_route_contexts` gives each route with its
  effective path.
- `app.openapi()` leaves out `include_in_schema=False` routes and plain Starlette
  routes. Such a route would be missing from the inventory, and it is the kind that
  bypasses the gate.

The gate is a FastAPI dependency, so it runs for an `APIRoute` only. The inventory
therefore fails when the app holds any other kind of route.
"""

import re
import uuid
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Final

from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from httpx2 import Response
from starlette.testclient import TestClient

from kanakku.platform.web.gate import PUBLIC_ROUTES, SAFE_METHODS

PATH_PARAMETER: Final = re.compile(r"\{[^}]+\}")
PROBLEM_MEDIA_TYPE: Final = "application/problem+json"


@dataclass(frozen=True, slots=True)
class InventoryRoute:
    """One method of one route, with its path template."""

    method: str
    template: str

    @property
    def key(self) -> tuple[str, str]:
        return (self.method, self.template)

    @property
    def label(self) -> str:
        return f"{self.method} {self.template}"

    @property
    def unsafe(self) -> bool:
        return self.method not in SAFE_METHODS

    def url(self) -> str:
        """The template with a random UUID for every path parameter."""
        return PATH_PARAMETER.sub(lambda _: str(uuid.uuid4()), self.template)


def route_inventory(app: FastAPI) -> list[InventoryRoute]:
    """Every method of every route of `app`. Fail on a route that is not an APIRoute."""
    inventory: list[InventoryRoute] = []
    for context in iter_route_contexts(app.routes):
        route = context.original_route
        assert isinstance(route, APIRoute), (
            f"{type(route).__name__} {context.path!r} is not an APIRoute,"
            " so the security gate does not run for it"
        )
        assert context.path is not None
        # A route with no methods would drop out of the inventory without a word.
        assert context.methods, context.path
        inventory.extend(
            InventoryRoute(method, context.path)
            for method in sorted(context.methods or ())
        )
    assert inventory, "the app has no routes"
    return inventory


def gated_routes(routes: Sequence[InventoryRoute]) -> list[InventoryRoute]:
    """The routes that are not public: each needs a session."""
    return [route for route in routes if route.key not in PUBLIC_ROUTES]


def unsafe_routes(routes: Sequence[InventoryRoute]) -> list[InventoryRoute]:
    return [route for route in routes if route.unsafe]


def send(
    client: TestClient, route: InventoryRoute, headers: Mapping[str, str]
) -> Response:
    """Send one request to the route. An unsafe method carries the body `{}`."""
    if route.unsafe:
        return client.request(route.method, route.url(), headers=headers, json={})
    return client.request(route.method, route.url(), headers=headers)


def problem_code(response: Response) -> str | None:
    """The `code` of a problem response; None for any other response."""
    if response.headers.get("content-type") != PROBLEM_MEDIA_TYPE:
        return None
    code = response.json().get("code")
    return code if isinstance(code, str) else None


def refusals(
    client: TestClient,
    routes: Sequence[InventoryRoute],
    headers: Mapping[str, str],
    *,
    status: int,
    code: str,
) -> list[str]:
    """Send a request to each route. Return a line for every other response."""
    failures: list[str] = []
    for route in routes:
        response = send(client, route, headers)
        found = (response.status_code, problem_code(response))
        if found != (status, code):
            failures.append(f"{route.label}: {found}, not {(status, code)}")
    return failures


@contextmanager
def without_cookies(client: TestClient) -> Iterator[None]:
    """Send the requests of the block with an empty cookie jar, then restore it."""
    jar = client.cookies.jar
    saved = list(jar)
    jar.clear()
    try:
        yield
    finally:
        jar.clear()
        for cookie in saved:
            jar.set_cookie(cookie)
