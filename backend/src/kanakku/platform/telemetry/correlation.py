"""Correlation IDs.

Every request gets one ID. It appears in the logs, in problem details, and in the
`X-Correlation-ID` response header. Caddy sends its request ID as `X-Request-ID`.
The middleware keeps that value only if it looks like a UUID, so a client cannot put
other text into the logs or the response headers.

The middleware is plain ASGI and needs no web framework at run time. Workers import
`correlation_id_var` without installing one.
"""

import re
from contextvars import ContextVar
from typing import TYPE_CHECKING, Final

from kanakku.kernel.ids import new_id

if TYPE_CHECKING:
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

correlation_id_var: ContextVar[str | None] = ContextVar("correlation_id", default=None)

REQUEST_ID_HEADER: Final = b"x-request-id"
CORRELATION_ID_HEADER: Final = b"x-correlation-id"

# The 36 characters of a UUID with hyphens. `fullmatch` allows no trailing newline.
_CORRELATION_ID: Final = re.compile(r"[0-9a-fA-F-]{36}")


def is_correlation_id(value: str) -> bool:
    """Return True if `value` has the shape of a correlation ID.

    The middleware applies this to `X-Request-ID`, and the log formatter applies it to
    a `correlation_id` extra, so neither writes text a client or a caller chose freely.
    """
    return _CORRELATION_ID.fullmatch(value) is not None


def current_correlation_id() -> str:
    """Return the ID of the current context. Generate and store one if none is set."""
    correlation_id = correlation_id_var.get()
    if correlation_id is None:
        correlation_id = str(new_id())
        correlation_id_var.set(correlation_id)
    return correlation_id


def _incoming_request_id(scope: Scope) -> str | None:
    """Return the first `X-Request-ID` header if it is well formed."""
    for name, value in scope.get("headers", ()):
        if name == REQUEST_ID_HEADER:
            text = value.decode("latin-1")
            return text if is_correlation_id(text) else None
    return None


class CorrelationMiddleware:
    """Set the correlation ID for each request and echo it as `X-Correlation-ID`."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in {"http", "websocket"}:
            await self.app(scope, receive, send)
            return

        correlation_id = _incoming_request_id(scope) or str(new_id())
        header = (CORRELATION_ID_HEADER, correlation_id.encode("latin-1"))

        async def send_with_header(message: Message) -> None:
            if message["type"] == "http.response.start":
                kept = [
                    pair
                    for pair in message.get("headers", ())
                    if pair[0].lower() != header[0]
                ]
                message["headers"] = [*kept, header]
            await send(message)

        token = correlation_id_var.set(correlation_id)
        try:
            await self.app(scope, receive, send_with_header)
        finally:
            correlation_id_var.reset(token)
