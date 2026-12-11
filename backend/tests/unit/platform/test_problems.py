import contextvars
import json
import logging
import re
from collections.abc import Callable, Iterator
from typing import Any
from uuid import UUID

import pytest
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, field_validator
from starlette.testclient import TestClient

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
from kanakku.platform.telemetry.correlation import correlation_id_var
from kanakku.platform.telemetry.logging import configure_logging
from kanakku.platform.web.app import create_app
from kanakku.platform.web.problems import (
    PROBLEM_RESPONSES,
    STATUS_BY_ERROR,
    problem_response,
    resolve_status,
)

VALID_ID = "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"
UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
PROBLEM_JSON = "application/problem+json"
PROBLEM_KEYS = {"type", "title", "status", "code", "detail", "correlation_id", "errors"}


class MissingRow(NotFound):
    """A subclass of a mapped type, with its own code."""

    default_code = "missing_row"


class GoneRow(MissingRow):
    """A subclass two levels below a mapped type."""


class Typed(BaseModel):
    count: int


class Checked(BaseModel):
    name: str

    @field_validator("name")
    @classmethod
    def reject(cls, value: str) -> str:
        message = f"rejected {value}"
        raise ValueError(message)


class Identified(BaseModel):
    id: UUID


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str


RAISERS: dict[str, Callable[[], Exception]] = {
    "validation-failed": lambda: ValidationFailed(
        "Check the fields.",
        errors=[FieldError(("body", "amount"), "too_small", "Too small.")],
    ),
    "idempotency-key-reused": lambda: IdempotencyKeyReused("Key reused."),
    "unauthenticated": lambda: Unauthenticated("Sign-in failed."),
    "step-up-required": StepUpRequired,
    "forbidden": Forbidden,
    "not-found": NotFound,
    "conflict": lambda: Conflict("Stale.", code="reconciled_period"),
    "precondition-required": PreconditionRequired,
    "rate": lambda: RateLimited(retry_after=7),
    "rate-zero": lambda: RateLimited(retry_after=0),
    "rate-negative": lambda: RateLimited(retry_after=-5),
    "unavailable": lambda: Unavailable("Maintenance.", retry_after=30),
    "unavailable-default": Unavailable,
    "conflict-with-retry-after": lambda: Conflict(retry_after=5),
    "unexpected": lambda: Unexpected("secret-detail", code="custom"),
    "unmapped": lambda: KanakkuError("secret-detail", code="custom"),
    "subclass": MissingRow,
    "deep-subclass": GoneRow,
    "boom": lambda: RuntimeError("boom secret-value"),
}

router = APIRouter()


@router.get("/raise/{name}")
async def raise_error(name: str) -> None:
    raise RAISERS[name]()


@router.get("/http/{status}")
async def raise_http(status: int) -> None:
    raise HTTPException(
        status_code=status, detail="secret-detail", headers={"X-Extra": "1"}
    )


@router.post("/typed")
async def typed(body: Typed) -> None:
    return None


@router.post("/checked")
async def checked(body: Checked) -> None:
    return None


@router.post("/identified")
async def identified(body: Identified) -> None:
    return None


@router.post("/strict")
async def strict(body: Strict) -> None:
    return None


@router.get("/query")
async def query(limit: int) -> None:
    return None


@pytest.fixture
def client() -> TestClient:
    app = create_app(service="test", routers=[router])
    return TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level
    yield
    root.handlers[:] = handlers
    root.setLevel(level)


def log_lines(capsys: pytest.CaptureFixture[str]) -> list[dict[str, Any]]:
    out = capsys.readouterr().out
    return [json.loads(line) for line in out.splitlines() if line.startswith("{")]


def all_subclasses(error_type: type[KanakkuError]) -> set[type[KanakkuError]]:
    direct = error_type.__subclasses__()
    return set(direct).union(*(all_subclasses(sub) for sub in direct))


# --- Status mapping -------------------------------------------------------------------


def test_every_error_type_has_a_status():
    assert set(KanakkuError.__subclasses__()) <= set(STATUS_BY_ERROR)
    for error_type in all_subclasses(KanakkuError):
        assert any(base in STATUS_BY_ERROR for base in error_type.__mro__), error_type


def test_the_status_table_is_read_only():
    with pytest.raises(TypeError):
        STATUS_BY_ERROR[NotFound] = 410  # type: ignore[index]


@pytest.mark.parametrize(
    ("error_type", "status"),
    [
        (ValidationFailed, 422),
        (IdempotencyKeyReused, 422),
        (Unauthenticated, 401),
        (StepUpRequired, 401),
        (Forbidden, 403),
        (NotFound, 404),
        (Conflict, 409),
        (PreconditionRequired, 428),
        (RateLimited, 429),
        (Unavailable, 503),
        (Unexpected, 500),
    ],
)
def test_resolve_status_follows_the_error_model(error_type, status):
    assert STATUS_BY_ERROR[error_type] == status
    assert resolve_status(error_type) == status


def test_resolve_status_walks_the_mro_for_a_subclass():
    assert resolve_status(MissingRow) == 404
    assert resolve_status(GoneRow) == 404


def test_resolve_status_falls_back_to_500_for_an_unmapped_error():
    assert resolve_status(KanakkuError) == 500


# --- Problem bodies -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "status", "code", "title"),
    [
        ("validation-failed", 422, "validation_failed", "Validation failed"),
        (
            "idempotency-key-reused",
            422,
            "idempotency_key_reused",
            "Idempotency key reused",
        ),
        ("unauthenticated", 401, "unauthenticated", "Authentication required"),
        ("step-up-required", 401, "step_up_required", "Step-up required"),
        ("forbidden", 403, "forbidden", "Forbidden"),
        ("not-found", 404, "not_found", "Not found"),
        ("conflict", 409, "reconciled_period", "Conflict"),
        (
            "precondition-required",
            428,
            "precondition_required",
            "Precondition required",
        ),
        ("rate", 429, "rate_limited", "Too many requests"),
        ("unavailable", 503, "unavailable", "Service unavailable"),
        ("unexpected", 500, "unexpected", "Unexpected error"),
        ("subclass", 404, "missing_row", "Not found"),
        ("deep-subclass", 404, "missing_row", "Not found"),
    ],
)
def test_each_error_becomes_a_problem(client, name, status, code, title):
    r = client.get(f"/raise/{name}")
    assert r.status_code == status
    assert r.headers["content-type"] == PROBLEM_JSON
    body = r.json()
    assert body["status"] == status and body["code"] == code and body["title"] == title
    assert body["type"] == f"/problems/{code}"
    assert set(body) <= PROBLEM_KEYS
    assert body["correlation_id"] == r.headers["X-Correlation-ID"]


def test_not_found_is_problem_json_with_correlation_id(client):
    r = client.get("/raise/not-found")
    assert (
        r.status_code == 404 and r.headers["content-type"] == "application/problem+json"
    )
    body = r.json()
    assert body["code"] == "not_found" and body["type"] == "/problems/not_found"
    assert body["correlation_id"] == r.headers["X-Correlation-ID"]


def test_detail_comes_from_the_error_and_is_omitted_when_there_is_none(client):
    assert client.get("/raise/unauthenticated").json()["detail"] == "Sign-in failed."
    assert "detail" not in client.get("/raise/not-found").json()


def test_field_errors_become_errors_with_loc_code_and_message(client):
    body = client.get("/raise/validation-failed").json()
    assert body["errors"] == [
        {"loc": ["body", "amount"], "code": "too_small", "message": "Too small."}
    ]
    assert "errors" not in client.get("/raise/not-found").json()


def test_a_valid_request_id_becomes_the_correlation_id(client):
    r = client.get("/raise/not-found", headers={"X-Request-ID": VALID_ID})
    assert r.headers["X-Correlation-ID"] == VALID_ID
    assert r.json()["correlation_id"] == VALID_ID


@pytest.mark.parametrize(
    "path", ["/raise/not-found", "/raise/rate", "/raise/boom", "/nowhere"]
)
def test_a_problem_carries_the_correlation_header_once(client, path):
    r = client.get(path, headers={"X-Request-ID": VALID_ID})
    assert r.headers.get_list("X-Correlation-ID") == [VALID_ID]


# --- Retry-After ----------------------------------------------------------------------


def test_rate_limited_sets_retry_after(client):
    assert client.get("/raise/rate").headers["Retry-After"] == "7"


@pytest.mark.parametrize(
    ("name", "status", "seconds"),
    [
        ("rate", 429, "7"),
        ("rate-zero", 429, "0"),
        ("rate-negative", 429, "0"),
        ("unavailable", 503, "30"),
        ("unavailable-default", 503, "60"),
    ],
)
def test_retry_after_is_a_non_negative_integer_number_of_seconds(
    client, name, status, seconds
):
    r = client.get(f"/raise/{name}")
    assert r.status_code == status
    assert r.headers["Retry-After"] == seconds


def test_only_429_and_503_carry_retry_after(client):
    assert "Retry-After" not in client.get("/raise/conflict-with-retry-after").headers
    assert "Retry-After" not in client.get("/raise/not-found").headers


# --- Unexpected errors ----------------------------------------------------------------


def test_unexpected_error_is_generic(client, capsys):
    configure_logging(service="api")
    r = client.get("/raise/boom")
    assert r.status_code == 500
    assert set(r.json()) <= {
        "type",
        "title",
        "status",
        "code",
        "detail",
        "correlation_id",
        "errors",
    }
    assert "Traceback" not in r.text and "boom" not in r.text
    assert r.headers["content-type"] == PROBLEM_JSON

    # The 500 is rendered outside the correlation middleware. It still carries the same
    # ID in the header, in the body, and in the log line.
    body = r.json()
    correlation_id = r.headers["X-Correlation-ID"]
    assert UUID_TEXT.fullmatch(correlation_id)
    assert body["correlation_id"] == correlation_id
    (line,) = [x for x in log_lines(capsys) if x["event"] == "unexpected_error"]
    assert line["correlation_id"] == correlation_id


def test_unexpected_error_keeps_the_request_id_in_header_body_and_log(client, capsys):
    configure_logging(service="api")
    r = client.get("/raise/boom", headers={"X-Request-ID": VALID_ID})
    assert r.headers["X-Correlation-ID"] == VALID_ID
    assert r.json()["correlation_id"] == VALID_ID
    (line,) = [x for x in log_lines(capsys) if x["event"] == "unexpected_error"]
    assert line["correlation_id"] == VALID_ID


def test_unexpected_error_log_line_has_the_type_and_no_message(client, capsys):
    configure_logging(service="api")
    client.get("/raise/boom")
    (line,) = [x for x in log_lines(capsys) if x["event"] == "unexpected_error"]
    assert line["level"] == "ERROR" and line["service"] == "api"
    assert line["exc_type"] == "RuntimeError" and line["exc_frames"]
    assert line["method"] == "GET" and line["route"] == "/raise/{name}"
    assert line["status"] == 500 and line["error_code"] == "unexpected"
    text = json.dumps(line)
    assert "boom" not in text and "secret-value" not in text


@pytest.mark.parametrize("name", ["unexpected", "unmapped"])
def test_a_500_kanakku_error_never_leaks_its_detail_or_code(client, capsys, name):
    configure_logging(service="api")
    r = client.get(f"/raise/{name}")
    body = r.json()
    assert r.status_code == 500
    assert body["code"] == "unexpected" and body["type"] == "/problems/unexpected"
    assert "detail" not in body and "secret-detail" not in r.text
    assert "custom" not in r.text
    (line,) = [x for x in log_lines(capsys) if x["event"] == "unexpected_error"]
    assert line["correlation_id"] == r.headers["X-Correlation-ID"]
    assert "secret-detail" not in json.dumps(line)


def test_handled_errors_are_not_logged_as_unexpected(client, capsys):
    configure_logging(service="api")
    client.get("/raise/not-found")
    client.get("/raise/rate")
    client.post("/typed", json={})
    assert [x for x in log_lines(capsys) if x["event"] == "unexpected_error"] == []


# --- Validation errors ----------------------------------------------------------------


def test_validation_error_does_not_echo_input(client):
    r = client.post("/typed", json={"count": "secret-value"})
    assert r.status_code == 422 and "secret-value" not in r.text
    assert r.json()["errors"][0]["loc"] == ["body", "count"]


def test_validation_error_is_a_problem_with_loc_code_and_message_only(client):
    r = client.post("/typed", json={"count": "secret-value"})
    body = r.json()
    assert r.headers["content-type"] == PROBLEM_JSON
    assert body["status"] == 422 and body["code"] == "validation_failed"
    assert body["type"] == "/problems/validation_failed"
    assert body["correlation_id"] == r.headers["X-Correlation-ID"]
    assert set(body) <= PROBLEM_KEYS
    (error,) = body["errors"]
    assert set(error) == {"loc", "code", "message"}
    assert error["code"] == "int_parsing"
    assert error["message"].startswith("Input should be a valid integer")


def test_a_missing_field_has_the_pydantic_message(client):
    (error,) = client.post("/typed", json={}).json()["errors"]
    assert error == {
        "loc": ["body", "count"],
        "code": "missing",
        "message": "Field required",
    }


def test_a_query_parameter_error_names_its_location(client):
    r = client.get("/query", params={"limit": "secret-value"})
    assert r.status_code == 422 and "secret-value" not in r.text
    assert r.json()["errors"][0]["loc"] == ["query", "limit"]


def test_a_malformed_json_body_does_not_echo_the_body(client):
    r = client.post(
        "/typed",
        content='{"count": secret-value',
        headers={"Content-Type": "application/json"},
    )
    assert r.status_code == 422 and "secret-value" not in r.text
    assert r.json()["errors"][0]["code"] == "json_invalid"


def test_a_validator_message_is_replaced_by_a_fixed_one(client):
    r = client.post("/checked", json={"name": "secret-value"})
    assert r.status_code == 422 and "secret-value" not in r.text
    assert "rejected" not in r.text
    (error,) = r.json()["errors"]
    assert error["code"] == "value_error" and error["message"] == "Invalid value"


def test_a_parser_message_that_may_quote_the_input_is_replaced(client):
    r = client.post("/identified", json={"id": "secret-value"})
    assert r.status_code == 422
    (error,) = r.json()["errors"]
    assert error["code"] == "uuid_parsing" and error["message"] == "Invalid value"


def test_an_unknown_field_is_reported_by_code(client):
    r = client.post("/strict", json={"label": "x", "extra": "secret-value"})
    assert r.status_code == 422 and "secret-value" not in r.text
    assert r.json()["errors"][0]["code"] == "extra_forbidden"


# --- Starlette HTTP errors ------------------------------------------------------------


def test_an_unknown_route_is_a_not_found_problem(client):
    r = client.get("/nowhere")
    assert r.status_code == 404 and r.headers["content-type"] == PROBLEM_JSON
    body = r.json()
    assert body["code"] == "not_found" and body["type"] == "/problems/not_found"
    assert body["title"] == "Not found" and "detail" not in body
    assert body["correlation_id"] == r.headers["X-Correlation-ID"]


def test_a_wrong_method_is_a_method_not_allowed_problem(client):
    r = client.post("/raise/not-found")
    assert r.status_code == 405 and r.headers["content-type"] == PROBLEM_JSON
    body = r.json()
    assert body["status"] == 405
    assert body["code"] == "method_not_allowed"
    assert body["type"] == "/problems/method_not_allowed"
    assert body["title"] == "Method not allowed"
    assert set(body) <= PROBLEM_KEYS
    assert body["correlation_id"] == r.headers["X-Correlation-ID"]
    assert "GET" in r.headers["Allow"]


def test_another_http_error_is_generic_and_keeps_its_headers(client):
    r = client.get("/http/400")
    assert r.status_code == 400 and r.headers["content-type"] == PROBLEM_JSON
    body = r.json()
    assert body["code"] == "bad_request" and body["title"] == "Bad request"
    assert "detail" not in body and "secret-detail" not in r.text
    assert r.headers["X-Extra"] == "1"


def test_an_http_error_with_an_unknown_status_gets_a_generic_code(client):
    r = client.get("/http/499")
    assert r.status_code == 499
    assert r.json()["code"] == "http_error" and r.json()["title"] == "HTTP error"


@pytest.mark.parametrize("status", [204, 304])
def test_an_http_status_that_forbids_a_body_has_none(client, status):
    r = client.get(f"/http/{status}")
    assert r.status_code == status and r.content == b""
    assert r.headers["X-Extra"] == "1"


# --- problem_response -----------------------------------------------------------------


def test_problem_response_builds_the_body_and_the_headers():
    response = problem_response(
        RateLimited("Slow down.", retry_after=3), correlation_id=VALID_ID
    )
    assert response.status_code == 429
    assert response.media_type == PROBLEM_JSON
    assert response.headers["retry-after"] == "3"
    assert response.headers["x-correlation-id"] == VALID_ID
    assert json.loads(bytes(response.body)) == {
        "type": "/problems/rate_limited",
        "title": "Too many requests",
        "status": 429,
        "code": "rate_limited",
        "detail": "Slow down.",
        "correlation_id": VALID_ID,
    }


def test_problem_response_reads_the_correlation_id_from_the_context():
    def build() -> bytes:
        correlation_id_var.set(VALID_ID)
        return bytes(problem_response(NotFound()).body)

    assert json.loads(contextvars.Context().run(build))["correlation_id"] == VALID_ID


def test_problem_response_for_an_unmapped_error_is_a_generic_500():
    response = problem_response(KanakkuError("secret-detail"), correlation_id=VALID_ID)
    assert response.status_code == 500
    assert b"secret-detail" not in bytes(response.body)
    assert json.loads(bytes(response.body))["code"] == "unexpected"


# --- OpenAPI documentation ------------------------------------------------------------


def test_problem_responses_document_the_problem_media_type():
    assert set(PROBLEM_RESPONSES) == {400, 401, 403, 404, 409, 422, 428, 429, 503}
    for response in PROBLEM_RESPONSES.values():
        assert response["description"]
        assert set(response["content"]) == {PROBLEM_JSON}
    assert (
        PROBLEM_RESPONSES[429]["headers"]["Retry-After"]["schema"]["type"] == "integer"
    )
    assert (
        PROBLEM_RESPONSES[503]["headers"]["Retry-After"]["schema"]["type"] == "integer"
    )
