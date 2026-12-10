"""The app factory shared by every FastAPI process (ARCHITECTURE 6, AD-18).

`create_app` builds the app, and nothing else: no database, no settings, no logging. A
process entry point wires those and passes its routers.
"""

from collections.abc import Sequence
from typing import Any

from fastapi import APIRouter, FastAPI, params
from starlette.types import ASGIApp, Receive, Scope, Send

from kanakku.platform.telemetry.correlation import (
    CorrelationMiddleware,
    current_correlation_id,
)
from kanakku.platform.web.health import live_router
from kanakku.platform.web.problems import (
    CORRELATION_ID_SCOPE_KEY,
    PROBLEM_RESPONSES,
    add_problem_schemas,
    install_problem_handlers,
)


class _CorrelationIdInScope:
    """Copy the request's correlation ID into the ASGI scope.

    Starlette renders a 500 outside every middleware, after `CorrelationMiddleware` has
    reset its context variable. The scope outlives it, so the 500 handler can still send
    the ID in the header, the body, and the log line. Install this middleware inside
    `CorrelationMiddleware`, which sets the ID.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"}:
            scope[CORRELATION_ID_SCOPE_KEY] = current_correlation_id()
        await self.app(scope, receive, send)


class _App(FastAPI):
    def openapi(self) -> dict[str, Any]:
        schema = super().openapi()
        add_problem_schemas(schema)
        return schema


def create_app(
    *,
    service: str,
    routers: Sequence[APIRouter],
    dependencies: Sequence[params.Depends] = (),
) -> FastAPI:
    """Build a FastAPI app with correlation IDs, problem details, and `/health/live`.

    `dependencies` and the documented problem responses apply to `routers` only. The
    liveness route stays public and undocumented beyond its 200. The app serves no
    Swagger UI, no ReDoc, and no schema route. `app.openapi()` still builds the schema
    for the generated client. `service` names the app in that schema.
    """
    app = _App(
        title=f"kanakku-{service}",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    install_problem_handlers(app)
    # Starlette makes the middleware added last the outermost one.
    app.add_middleware(_CorrelationIdInScope)
    app.add_middleware(CorrelationMiddleware)
    app.include_router(live_router)
    for router in routers:
        app.include_router(
            router, dependencies=list(dependencies), responses=PROBLEM_RESPONSES
        )
    return app
