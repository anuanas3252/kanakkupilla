"""The security gate: one dependency in front of every API route (SR-03, SR-05).

`create_app` applies `security_gate` to every router it is given. The health routers
are included without it. The gate reads its `GateConfig` from `app.state.gate` and,
for each request, runs these checks in this order. The first that fails ends the
request with a problem response:

1. An unsafe method (anything but GET, HEAD, and OPTIONS) needs exactly one `Origin`
   header, equal as a string to `public_origin`, or it gets 403 `origin_mismatch`.
   This applies to public routes too.
2. A public route (`PUBLIC_ROUTES`) needs no session. For an unsafe method,
   maintenance mode gives 503 with `Retry-After: 60`. The gate then lets it through.
3. Any other route needs the session cookie, or it gets 401 `unauthenticated`.
4. The cookie must name a valid session (`resolve_session`), or it gets the same 401.
   A missing, malformed, unknown, revoked, idle, or expired session all look alike.
5. The gate sets `request.state.principal`, `.session_token`, and `.step_up_at`.
6. An unsafe method needs exactly one `X-CSRF-Token` header that matches the session,
   or it gets 403 `csrf_failed`.
7. For an unsafe method, maintenance mode gives 503 with `Retry-After: 60`, except on
   the routes in `MAINTENANCE_EXEMPT`.

A route is public only by its method and its template, never by the URL path a client
sent. The template is the matched route's `path`, and the gate also checks that this
template is the one the request was routed by: FastAPI keeps an included router's
prefix outside its routes' `path`, so a route mounted under another prefix must not
inherit the public template of its relative path. An unmatched request never reaches
the gate (the router answers 404, 405, or a slash redirect first).

The clock is read once per request. Nothing here logs, and no problem response holds a
token, a cookie, or the reason a session was refused.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final

from fastapi import Request
from fastapi.routing import APIRoute

from kanakku.kernel.clock import Clock
from kanakku.kernel.errors import Forbidden, Unauthenticated, Unavailable
from kanakku.platform.db.maintenance import maintenance_state
from kanakku.platform.db.uow import UowFactory
from kanakku.platform.security.crypto import KEY_SIZE
from kanakku.platform.security.csrf import CSRF_HEADER, csrf_matches
from kanakku.platform.security.session import SESSION_COOKIE, resolve_session

PUBLIC_ROUTES: Final[frozenset[tuple[str, str]]] = frozenset(
    {
        ("POST", "/api/v1/auth/sign-in"),
        ("GET", "/health/live"),
        ("GET", "/health/ready"),
    }
)
MAINTENANCE_EXEMPT: Final = frozenset({("POST", "/api/v1/auth/sign-out")})
SAFE_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})

MAINTENANCE_RETRY_AFTER: Final = 60
_ORIGIN_HEADER: Final = "origin"
_ONE_SECOND: Final = timedelta(seconds=1)


@dataclass(frozen=True, slots=True)
class GateConfig:
    """What the gate needs, set once at start-up on `app.state.gate`.

    `maintenance` answers whether maintenance mode is on; the gate calls it only for
    unsafe methods. `maintenance_flag` builds the one that reads `ops.maintenance`.
    """

    public_origin: str
    csrf_key: bytes = field(repr=False)
    session_idle: timedelta
    uow: UowFactory
    clock: Clock
    maintenance: Callable[[], bool]

    def __post_init__(self) -> None:
        # An empty origin would match an empty `Origin` header.
        if not self.public_origin:
            message = "public_origin must not be empty"
            raise ValueError(message)
        if len(self.csrf_key) < KEY_SIZE:
            message = f"csrf key must be at least {KEY_SIZE} bytes"
            raise ValueError(message)
        if self.session_idle < _ONE_SECOND:
            message = "session_idle must be at least one second"
            raise ValueError(message)


def maintenance_flag(uow: UowFactory) -> Callable[[], bool]:
    """Return a callable that reads `ops.maintenance` in a unit of work of its own."""

    def maintenance_on() -> bool:
        with uow(None) as unit:
            return maintenance_state(unit.session.connection()).enabled

    return maintenance_on


def gate_config(request: Request) -> GateConfig:
    """The app's `GateConfig`. A missing one is a wiring bug: it raises, so a 500."""
    config = getattr(request.app.state, "gate", None)
    if not isinstance(config, GateConfig):
        message = "app.state.gate is not a GateConfig"
        raise TypeError(message)
    return config


def _single_header(request: Request, name: str) -> str | None:
    """The value of a header sent exactly once; None if absent or repeated."""
    values = request.headers.getlist(name)
    return values[0] if len(values) == 1 else None


def _route_template(request: Request) -> str | None:
    """The template of the matched route, if the request was routed by it.

    None for anything that is not a FastAPI route, and for a route whose own template
    does not match the routed path (it sits under an include prefix).
    """
    route = request.scope.get("route")
    if not isinstance(route, APIRoute):
        return None
    path: str = request.scope["path"]
    root_path: str = request.scope.get("root_path", "")
    if root_path and path.startswith(f"{root_path}/"):
        path = path.removeprefix(root_path)
    if route.path_regex.match(path) is None:
        return None
    return route.path


def _check_maintenance(config: GateConfig) -> None:
    if config.maintenance():
        raise Unavailable(retry_after=MAINTENANCE_RETRY_AFTER)


def security_gate(request: Request) -> None:
    """Authenticate the request and apply Origin, CSRF, and maintenance (see above).

    A plain `def`: FastAPI runs it in its thread pool, because it calls the database.
    """
    config = gate_config(request)
    method = request.method
    unsafe = method not in SAFE_METHODS
    template = _route_template(request)

    if unsafe and _single_header(request, _ORIGIN_HEADER) != config.public_origin:
        raise Forbidden(code="origin_mismatch")

    if template is not None and (method, template) in PUBLIC_ROUTES:
        if unsafe:
            _check_maintenance(config)
        return

    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        raise Unauthenticated()
    context = resolve_session(
        config.uow, token, now=config.clock.now(), idle=config.session_idle
    )
    if context is None:
        raise Unauthenticated()

    request.state.principal = context.principal
    request.state.session_token = token
    request.state.step_up_at = context.step_up_at

    if not unsafe:
        return
    if not csrf_matches(token, _single_header(request, CSRF_HEADER), config.csrf_key):
        raise Forbidden(code="csrf_failed")
    if (method, template) not in MAINTENANCE_EXEMPT:
        _check_maintenance(config)
