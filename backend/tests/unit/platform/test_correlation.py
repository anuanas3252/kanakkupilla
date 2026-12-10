import asyncio
import contextvars
import re
from collections.abc import MutableMapping
from typing import Any

import pytest
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route
from starlette.testclient import TestClient

from kanakku.platform.telemetry.correlation import (
    CorrelationMiddleware,
    correlation_id_var,
    current_correlation_id,
)

VALID_ID = "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"
UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


async def _receive() -> MutableMapping[str, Any]:
    return {"type": "http.request", "body": b"", "more_body": False}


async def _discard(message: MutableMapping[str, Any]) -> None:
    return None


async def _echo(request: Request) -> JSONResponse:
    return JSONResponse({"cid": current_correlation_id()})


def app_with_middleware() -> Starlette:
    app = Starlette(routes=[Route("/echo", _echo)])
    app.add_middleware(CorrelationMiddleware)
    return app


def test_correlation_rejects_malformed_request_id():
    client = TestClient(app_with_middleware())
    r = client.get("/echo", headers={"X-Request-ID": "abc\r\nInjected: 1"})
    assert re.fullmatch(r"[0-9a-f-]{36}", r.headers["X-Correlation-ID"])
    assert "Injected" not in r.headers
    assert r.json()["cid"] == r.headers["X-Correlation-ID"]


def test_correlation_keeps_valid_request_id():
    rid = "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"
    r = TestClient(app_with_middleware()).get("/echo", headers={"X-Request-ID": rid})
    assert r.headers["X-Correlation-ID"] == rid and r.json()["cid"] == rid


def test_correlation_keeps_an_upper_case_request_id_as_sent():
    rid = VALID_ID.upper()
    r = TestClient(app_with_middleware()).get("/echo", headers={"X-Request-ID": rid})
    assert r.headers["X-Correlation-ID"] == rid


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "short",
        VALID_ID[:-1],
        VALID_ID + "0",
        VALID_ID.replace("-", "_"),
        "z" * 36,
        VALID_ID + "\n",
        " " + VALID_ID,
    ],
)
def test_correlation_replaces_every_request_id_that_does_not_match(bad):
    r = TestClient(app_with_middleware()).get("/echo", headers={"X-Request-ID": bad})
    assert UUID_TEXT.fullmatch(r.headers["X-Correlation-ID"])
    assert r.headers["X-Correlation-ID"] != bad


def test_correlation_generates_a_new_id_for_each_request_without_one():
    client = TestClient(app_with_middleware())
    first = client.get("/echo").headers["X-Correlation-ID"]
    second = client.get("/echo").headers["X-Correlation-ID"]
    assert UUID_TEXT.fullmatch(first) and UUID_TEXT.fullmatch(second)
    assert first != second


def test_correlation_header_is_not_duplicated_when_the_app_sets_it():
    async def sets_header(request: Request) -> JSONResponse:
        return JSONResponse({}, headers={"X-Correlation-ID": "from-the-app"})

    app = Starlette(routes=[Route("/own", sets_header)])
    app.add_middleware(CorrelationMiddleware)
    r = TestClient(app).get("/own", headers={"X-Request-ID": VALID_ID})
    assert r.headers.get_list("X-Correlation-ID") == [VALID_ID]


def test_correlation_context_is_cleared_after_the_request():
    sent: list[MutableMapping[str, Any]] = []
    seen_inside: list[str | None] = []

    async def inner(scope, receive, send):
        seen_inside.append(correlation_id_var.get())
        await send({"type": "http.response.start", "status": 204, "headers": []})
        await send({"type": "http.response.body", "body": b""})

    async def send(message):
        sent.append(message)

    async def run() -> str | None:
        scope = {
            "type": "http",
            "headers": [(b"x-request-id", VALID_ID.encode("latin-1"))],
        }
        await CorrelationMiddleware(inner)(scope, _receive, send)
        return correlation_id_var.get()

    assert asyncio.run(run()) is None
    assert seen_inside == [VALID_ID]
    assert (b"x-correlation-id", VALID_ID.encode("latin-1")) in sent[0]["headers"]


def test_correlation_context_is_cleared_when_the_app_raises():
    async def failing(scope, receive, send):
        raise RuntimeError

    async def run() -> str | None:
        with pytest.raises(RuntimeError):
            await CorrelationMiddleware(failing)(
                {"type": "http", "headers": []}, _receive, _discard
            )
        return correlation_id_var.get()

    assert asyncio.run(run()) is None


def test_correlation_passes_lifespan_scopes_through_untouched():
    seen: list[str] = []

    async def inner(scope, receive, send):
        seen.append(scope["type"])

    asyncio.run(CorrelationMiddleware(inner)({"type": "lifespan"}, _receive, _discard))
    assert seen == ["lifespan"]


def test_current_correlation_id_generates_and_stores_an_id():
    ctx = contextvars.Context()
    first = ctx.run(current_correlation_id)
    assert UUID_TEXT.fullmatch(first)
    assert ctx.run(current_correlation_id) == first
    assert ctx.run(correlation_id_var.get) == first


def test_current_correlation_id_returns_the_id_already_set():
    def read() -> str:
        correlation_id_var.set(VALID_ID)
        return current_correlation_id()

    assert contextvars.Context().run(read) == VALID_ID


def test_correlation_id_var_defaults_to_none():
    assert contextvars.Context().run(correlation_id_var.get) is None
