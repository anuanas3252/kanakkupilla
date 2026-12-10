"""The OpenAPI document is the contract of the API (Task 22; AD-19, FRE-05, CON-08).

`packages/api-client/openapi.json` is the committed snapshot of `app.openapi()`, and
the web client is generated from it. These tests need no database: they build the app
with the offline settings of `export_openapi`. When one fails, run `make gen-client`,
read the diff of `packages/api-client`, and commit it with the change that caused it.

The snapshot test and the generated-client diff of `make test-contract` cover the two
halves of FRE-05. The Schemathesis run is an integration test
(`tests/integration/api/test_api_fuzz.py`), because it needs the database.
"""

import json
import re
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Final, NoReturn

import pytest

from kanakku.entrypoints.api import build_app
from kanakku.entrypoints.export_openapi import main, offline_settings
from kanakku.platform.config import require_app_key
from kanakku.platform.security.crypto import sealer_from_secret
from kanakku.platform.web.gate import PUBLIC_ROUTES
from kanakku.platform.web.problems import PROBLEM_MEDIA_TYPE
from tests.logging_state import preserved_logging

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
OPENAPI_JSON: Final = REPO_ROOT / "packages" / "api-client" / "openapi.json"
HTTP_METHODS: Final = frozenset(
    {"get", "put", "post", "delete", "options", "head", "patch"}
)
PROBLEM_REF: Final = "#/components/schemas/Problem"
# The web client calls the identity operations by these names. A rename breaks it.
IDENTITY_OPERATION_IDS: Final = frozenset(
    {
        "signIn",
        "getSession",
        "signOut",
        "listSessions",
        "revokeAllSessions",
        "stepUp",
        "changePassword",
        "regenerateRecoveryCodes",
        "startTotpEnrolment",
        "confirmTotpEnrolment",
    }
)
# An operation id is camelCase: the client turns it into a function name.
OPERATION_ID: Final = re.compile(r"[a-z][A-Za-z0-9]*")


def build_offline_schema() -> dict[str, Any]:
    """`app.openapi()` of the offline app, as it is after a trip through JSON."""
    with preserved_logging():
        app = build_app(offline_settings())
        try:
            document: dict[str, Any] = json.loads(
                json.dumps(app.openapi(), sort_keys=True)
            )
        finally:
            app.state.engine.dispose()
    return document


@pytest.fixture(scope="module")
def schema() -> dict[str, Any]:
    return build_offline_schema()


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """`main` builds the app, and `build_app` configures logging for the process."""
    with preserved_logging():
        yield


def operations(schema: dict[str, Any]) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """Yield (METHOD, path, operation) for every operation of the document."""
    for path, item in schema["paths"].items():
        for method, operation in item.items():
            if method in HTTP_METHODS:
                yield method.upper(), path, operation


def takes_input(operation: dict[str, Any]) -> bool:
    return bool(operation.get("parameters") or operation.get("requestBody"))


def test_committed_openapi_matches_app(schema):
    committed = json.loads(OPENAPI_JSON.read_text(encoding="utf-8"))
    assert committed == schema, (
        "packages/api-client/openapi.json is out of date: run `make gen-client`"
    )


def test_every_operation_documents_problem_responses(schema):
    failures: list[str] = []
    for method, path, operation in operations(schema):
        expected = []
        if (method, path) not in PUBLIC_ROUTES:
            expected.append("401")
        if takes_input(operation):
            expected.append("422")
        for status in expected:
            content = operation["responses"].get(status, {}).get("content", {})
            if PROBLEM_MEDIA_TYPE not in content:
                failures.append(f"{method} {path}: no {status} as {PROBLEM_MEDIA_TYPE}")
    assert not failures, failures
    # Without this the loops above could pass over an empty document.
    assert any(takes_input(operation) for _, _, operation in operations(schema))


def test_error_responses_are_only_problem_json(schema):
    # FastAPI documents a 422 as `application/json` with its own schema unless the
    # router overrides it. The readiness probe has its own 503 body: it is no problem.
    failures: list[str] = []
    for method, path, operation in operations(schema):
        if path.startswith("/health/"):
            continue
        for status, response in operation["responses"].items():
            if int(status) < 400:
                continue
            content = response.get("content", {})
            schema_ref = (
                content.get(PROBLEM_MEDIA_TYPE, {}).get("schema", {}).get("$ref")
            )
            if list(content) != [PROBLEM_MEDIA_TYPE] or schema_ref != PROBLEM_REF:
                failures.append(f"{method} {path} {status}: {sorted(content)}")
    assert not failures, failures


def test_operation_ids_are_unique_and_readable(schema):
    ids = [operation["operationId"] for _, _, operation in operations(schema)]
    assert len(ids) == len(set(ids)), "an operation id is used twice"
    assert all(OPERATION_ID.fullmatch(operation_id) for operation_id in ids), ids
    assert set(ids) >= IDENTITY_OPERATION_IDS


def test_offline_settings_hold_a_usable_dummy_key():
    settings = offline_settings()
    assert settings.db_host == "offline"
    # The key opens a ring, so `build_app` accepts it.
    assert sealer_from_secret(require_app_key(settings)).master_key()
    assert (settings.alembic_dir / "env.py").is_file()


def test_export_writes_sorted_indented_json(tmp_path, schema):
    target = tmp_path / "openapi.json"
    assert main([str(target)]) == 0
    text = target.read_text(encoding="utf-8")
    assert text == json.dumps(schema, sort_keys=True, indent=2) + "\n"


def test_export_needs_no_database(tmp_path, monkeypatch):
    def refuse(*args: object, **kwargs: object) -> NoReturn:
        pytest.fail("the export opened a connection or looked up a host")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)
    assert main([str(tmp_path / "openapi.json")]) == 0


def test_export_names_its_usage_on_a_missing_path(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main([])
    assert exit_info.value.code == 2
    assert "usage" in capsys.readouterr().err.lower()
