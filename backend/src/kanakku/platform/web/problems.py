"""RFC 9457 problem details (AD-18).

Domain code raises the typed errors of `kanakku.kernel.errors`. This module is the
only place that turns them into responses. Every error response is
`application/problem+json` with the keys `type`, `title`, `status`, `code`, `detail`,
`correlation_id`, and `errors`, and it carries `X-Correlation-ID`.

A response holds field locations and fixed messages. It never holds a submitted value,
a traceback, or an exception message (SR-20):

- A validation error keeps the field location, the error code, and a message that
  cannot quote the input. Only messages that pydantic builds from the schema are
  passed on. The location is the client's own path: for an unknown field it ends with
  the key that the client sent.
- A 500 is generic. The log line `unexpected_error` holds the exception type and its
  frames.
"""

import logging
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from types import MappingProxyType
from typing import Any, Final, NamedTuple, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from kanakku.kernel.errors import (
    Conflict,
    FieldError,
    Forbidden,
    IdempotencyKeyReused,
    KanakkuError,
    NotFound,
    PreconditionRequired,
    RateLimited,
    StepUpRequired,
    Unauthenticated,
    Unavailable,
    Unexpected,
    ValidationFailed,
)
from kanakku.platform.telemetry.correlation import current_correlation_id

logger = logging.getLogger(__name__)

PROBLEM_MEDIA_TYPE: Final = "application/problem+json"
CORRELATION_ID_HEADER: Final = "X-Correlation-ID"

# `CorrelationMiddleware` resets its context variable before Starlette renders a 500, so
# the handler cannot read the ID from the context. `create_app` copies the ID into the
# ASGI scope under this key, where it outlives the middleware.
CORRELATION_ID_SCOPE_KEY: Final = "kanakku.correlation_id"

# `Retry-After` in seconds when an `Unavailable` error names no wait.
DEFAULT_RETRY_AFTER: Final = 60

PROBLEM_SCHEMA_NAME: Final = "Problem"
_PROBLEM_SCHEMA_REF: Final = f"#/components/schemas/{PROBLEM_SCHEMA_NAME}"

# Shown for a validation error whose pydantic message is not on the allowlist below.
_GENERIC_FIELD_MESSAGE: Final = "Invalid value"
_GENERIC_HTTP_CODE: Final = "http_error"
_GENERIC_HTTP_TITLE: Final = "HTTP error"

# Starlette must not send a body with these statuses.
_BODYLESS_STATUSES: Final = frozenset({HTTPStatus.NO_CONTENT, HTTPStatus.NOT_MODIFIED})
_RETRY_AFTER_STATUSES: Final = frozenset(
    {HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.SERVICE_UNAVAILABLE}
)

# Pydantic error types whose message cannot quote the input. The message is a fixed
# text or is built from the schema (a limit, a pattern, the allowed values). Other
# types may quote the input, so they get the generic message. Two examples are
# `value_error` (the text of a validator's exception) and `uuid_parsing` (it names the
# offending character).
_SAFE_MESSAGE_TYPES: Final = frozenset(
    {
        "bool_parsing",
        "bool_type",
        "decimal_parsing",
        "decimal_type",
        "dict_type",
        "enum",
        "extra_forbidden",
        "finite_number",
        "float_parsing",
        "float_type",
        "greater_than",
        "greater_than_equal",
        "int_from_float",
        "int_parsing",
        "int_parsing_size",
        "int_type",
        "json_invalid",
        "less_than",
        "less_than_equal",
        "list_type",
        "literal_error",
        "missing",
        "model_attributes_type",
        "multiple_of",
        "none_required",
        "string_pattern_mismatch",
        "string_too_long",
        "string_too_short",
        "string_type",
        "too_long",
        "too_short",
    }
)


class _Kind(NamedTuple):
    status: int
    title: str


# One row per error type. A new direct subclass of `KanakkuError` needs a row here. A
# subclass of a mapped type inherits the row of its nearest mapped ancestor.
_KINDS: Final[Mapping[type[KanakkuError], _Kind]] = MappingProxyType(
    {
        ValidationFailed: _Kind(422, "Validation failed"),
        IdempotencyKeyReused: _Kind(422, "Idempotency key reused"),
        Unauthenticated: _Kind(401, "Authentication required"),
        StepUpRequired: _Kind(401, "Step-up required"),
        Forbidden: _Kind(403, "Forbidden"),
        NotFound: _Kind(404, "Not found"),
        Conflict: _Kind(409, "Conflict"),
        PreconditionRequired: _Kind(428, "Precondition required"),
        RateLimited: _Kind(429, "Too many requests"),
        Unavailable: _Kind(503, "Service unavailable"),
        Unexpected: _Kind(500, "Unexpected error"),
    }
)

STATUS_BY_ERROR: Final[Mapping[type[KanakkuError], int]] = MappingProxyType(
    {error_type: kind.status for error_type, kind in _KINDS.items()}
)

_UNMAPPED: Final = _KINDS[Unexpected]


def _kind_of(error_type: type[KanakkuError]) -> _Kind:
    """Return the row of the nearest mapped class in the MRO. Unmapped means a 500."""
    for base in error_type.__mro__:
        if issubclass(base, KanakkuError) and base in _KINDS:
            return _KINDS[base]
    return _UNMAPPED


def resolve_status(error_type: type[KanakkuError]) -> int:
    """Return the HTTP status for an error type, or 500 if no ancestor is mapped."""
    return _kind_of(error_type).status


class FieldProblem(BaseModel):
    """One field error in a problem body."""

    loc: list[str | int]
    code: str
    message: str


class Problem(BaseModel):
    """The body of every error response. It also defines the OpenAPI schema."""

    type: str
    title: str
    status: int
    code: str
    detail: str | None = None
    correlation_id: str
    errors: list[FieldProblem] | None = None


def _retry_after_header(retry_after: int | None) -> str:
    seconds = DEFAULT_RETRY_AFTER if retry_after is None else max(0, retry_after)
    return str(seconds)


def _render(  # noqa: PLR0913 - one keyword for each key of the body
    *,
    status: int,
    title: str,
    code: str,
    correlation_id: str,
    detail: str | None = None,
    errors: Sequence[FieldError] = (),
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    problem = Problem(
        type=f"/problems/{code}",
        title=title,
        status=status,
        code=code,
        detail=detail,
        correlation_id=correlation_id,
        errors=[
            FieldProblem(loc=list(e.loc), code=e.code, message=e.message)
            for e in errors
        ]
        or None,
    )
    return JSONResponse(
        problem.model_dump(exclude_none=True),
        status_code=status,
        headers={**(headers or {}), CORRELATION_ID_HEADER: correlation_id},
        media_type=PROBLEM_MEDIA_TYPE,
    )


def problem_response(
    error: KanakkuError, *, correlation_id: str | None = None
) -> JSONResponse:
    """Build the problem response for an error.

    The correlation ID is the one of the current request unless the caller passes one.
    A 429 or 503 carries `Retry-After` in whole seconds (60 when an `Unavailable` error
    names none, and never negative). A 500 is generic: it has no detail, no field
    errors, and the code `unexpected`, whatever the error holds.
    """
    kind = _kind_of(type(error))
    correlation_id = correlation_id or current_correlation_id()
    if kind.status == HTTPStatus.INTERNAL_SERVER_ERROR:
        return _render(
            status=kind.status,
            title=kind.title,
            code=Unexpected.default_code,
            correlation_id=correlation_id,
        )
    headers = None
    if kind.status in _RETRY_AFTER_STATUSES:
        headers = {"Retry-After": _retry_after_header(error.retry_after)}
    return _render(
        status=kind.status,
        title=kind.title,
        code=error.code,
        correlation_id=correlation_id,
        detail=error.detail,
        errors=error.errors,
        headers=headers,
    )


def _request_correlation_id(request: Request) -> str:
    scoped = request.scope.get(CORRELATION_ID_SCOPE_KEY)
    return scoped if isinstance(scoped, str) else current_correlation_id()


def _log_unexpected(request: Request, exc: BaseException, correlation_id: str) -> None:
    """Log the exception type and frames. The formatter drops the message (SR-20)."""
    extra: dict[str, object] = {
        "kp_correlation_id": correlation_id,
        "kp_method": request.method,
        "kp_status": HTTPStatus.INTERNAL_SERVER_ERROR.value,
        "kp_error_code": Unexpected.default_code,
    }
    route_path = getattr(request.scope.get("route"), "path", None)
    if isinstance(route_path, str):
        extra["kp_route"] = route_path
    logger.error("unexpected_error", exc_info=exc, extra=extra)


async def _handle_kanakku_error(request: Request, exc: Exception) -> JSONResponse:
    error = cast(KanakkuError, exc)
    correlation_id = _request_correlation_id(request)
    if resolve_status(type(error)) == HTTPStatus.INTERNAL_SERVER_ERROR:
        _log_unexpected(request, error, correlation_id)
    return problem_response(error, correlation_id=correlation_id)


def _field_error(item: Mapping[str, Any]) -> FieldError:
    """Keep the location, the type, and a message that cannot quote the input.

    The pydantic item also holds `input` and `ctx`. Neither is read.
    """
    code = str(item.get("type", "invalid"))
    message = str(item.get("msg", ""))
    return FieldError(
        loc=tuple(
            part if isinstance(part, str | int) else str(part)
            for part in item.get("loc", ())
        ),
        code=code,
        message=message if code in _SAFE_MESSAGE_TYPES else _GENERIC_FIELD_MESSAGE,
    )


async def _handle_validation_error(request: Request, exc: Exception) -> JSONResponse:
    failure = cast(RequestValidationError, exc)
    error = ValidationFailed(errors=[_field_error(item) for item in failure.errors()])
    return problem_response(error, correlation_id=_request_correlation_id(request))


def _http_problem(status: int) -> tuple[str, str]:
    """Return the code and title for a Starlette `HTTPException` status."""
    if status == HTTPStatus.NOT_FOUND:
        return NotFound.default_code, _KINDS[NotFound].title
    try:
        known = HTTPStatus(status)
    except ValueError:
        return _GENERIC_HTTP_CODE, _GENERIC_HTTP_TITLE
    return known.name.lower(), known.phrase.capitalize()


async def _handle_http_exception(request: Request, exc: Exception) -> Response:
    """Turn a Starlette error into a problem. Its `detail` text is never sent."""
    http_error = cast(StarletteHTTPException, exc)
    status = http_error.status_code
    if status in _BODYLESS_STATUSES:
        return Response(status_code=status, headers=http_error.headers)
    code, title = _http_problem(status)
    return _render(
        status=status,
        title=title,
        code=code,
        correlation_id=_request_correlation_id(request),
        headers=http_error.headers,
    )


async def _handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
    correlation_id = _request_correlation_id(request)
    _log_unexpected(request, exc, correlation_id)
    return problem_response(Unexpected(), correlation_id=correlation_id)


def install_problem_handlers(app: FastAPI) -> None:
    """Send every error of the app through the problem-details renderers.

    The `Exception` handler is the one Starlette runs outside all middleware, after the
    correlation middleware has finished. It reads the ID from the ASGI scope
    (`CORRELATION_ID_SCOPE_KEY`), so `create_app` must keep the scope middleware inside
    the correlation middleware.
    """
    app.add_exception_handler(KanakkuError, _handle_kanakku_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected)


def _documented(description: str, *, retry_after: bool = False) -> dict[str, Any]:
    response: dict[str, Any] = {
        "description": description,
        "content": {PROBLEM_MEDIA_TYPE: {"schema": {"$ref": _PROBLEM_SCHEMA_REF}}},
    }
    if retry_after:
        response["headers"] = {
            "Retry-After": {
                "description": "Whole seconds to wait before the next request.",
                "schema": {"type": "integer", "minimum": 0},
            }
        }
    return response


# Applied to every router `create_app` includes. FastAPI would otherwise document a 422
# as `application/json` with its own schema, which the API never sends.
PROBLEM_RESPONSES: dict[int | str, dict[str, Any]] = {
    400: _documented("The request body could not be read."),
    401: _documented("Not signed in, or step-up is required."),
    403: _documented("The caller may not do this."),
    404: _documented("The record does not exist, or it belongs to another owner."),
    409: _documented("The request conflicts with the current state."),
    422: _documented("The request is invalid, or an idempotency key was reused."),
    428: _documented("A required precondition header, such as If-Match, is missing."),
    429: _documented("Too many requests. Wait for Retry-After.", retry_after=True),
    503: _documented(
        "The service is in maintenance or a dependency is down. Wait for Retry-After.",
        retry_after=True,
    ),
}


def add_problem_schemas(openapi: dict[str, Any]) -> None:
    """Put `Problem` and `FieldProblem` into the components of an OpenAPI document.

    `PROBLEM_RESPONSES` refers to them, and FastAPI adds only the models that a response
    names with `model=`. Naming one would also document an `application/json` body.
    """
    schemas = openapi.setdefault("components", {}).setdefault("schemas", {})
    if PROBLEM_SCHEMA_NAME in schemas:
        return
    definition = Problem.model_json_schema(
        ref_template="#/components/schemas/{model}", mode="serialization"
    )
    schemas.update(definition.pop("$defs", {}))
    schemas[PROBLEM_SCHEMA_NAME] = definition
