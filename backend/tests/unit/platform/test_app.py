import copy
from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute
from pydantic import BaseModel
from starlette.testclient import TestClient

from kanakku.kernel.errors import Unauthenticated
from kanakku.platform.web.app import create_app
from kanakku.platform.web.health import live_router
from kanakku.platform.web.problems import PROBLEM_RESPONSES

VALID_ID = "0193b2c4-1f2e-7a3b-8c4d-5e6f7a8b9c0d"
PROBLEM_JSON = "application/problem+json"
PROBLEM_STATUSES = {"401", "403", "404", "409", "422", "428", "429", "503"}


class Item(BaseModel):
    name: str


async def require_sign_in() -> None:
    raise Unauthenticated("Sign-in failed.")


def probe_router() -> APIRouter:
    router = APIRouter()

    @router.get("/probe", operation_id="getProbe")
    async def get_probe() -> dict[str, str]:
        return {"probe": "ok"}

    @router.post("/items", operation_id="createItem")
    async def create_item(item: Item) -> Item:
        return item

    return router


def build(**kwargs: Any) -> FastAPI:
    return create_app(service="test", routers=[probe_router()], **kwargs)


def refs(node: object) -> set[str]:
    """Return every `$ref` target in a JSON document."""
    if isinstance(node, dict):
        found = {node["$ref"]} if "$ref" in node else set()
        return found.union(*(refs(value) for value in node.values()))
    if isinstance(node, list):
        return set().union(*(refs(value) for value in node))
    return set()


# --- Liveness -------------------------------------------------------------------------


def test_live_returns_200_with_a_correlation_id():
    r = TestClient(build()).get("/health/live")
    assert r.status_code == 200
    assert r.json() == {"status": "live"}
    assert r.headers["X-Correlation-ID"]


def test_live_is_there_without_any_other_router():
    app = create_app(service="test", routers=[])
    assert TestClient(app).get("/health/live").json() == {"status": "live"}


def test_live_router_has_one_get_route():
    routes = [r for r in live_router.routes if isinstance(r, APIRoute)]
    assert [(r.path, r.methods) for r in routes] == [("/health/live", {"GET"})]
    assert len(live_router.routes) == 1


# --- The factory ----------------------------------------------------------------------


def test_the_app_serves_no_docs_and_no_schema():
    app = build()
    assert app.docs_url is None and app.redoc_url is None and app.openapi_url is None
    client = TestClient(app)
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        r = client.get(path)
        assert r.status_code == 404, path
        assert r.headers["content-type"] == PROBLEM_JSON


def test_the_given_routers_are_included():
    client = TestClient(build())
    assert client.get("/probe").json() == {"probe": "ok"}


def test_every_response_carries_a_correlation_id_and_keeps_a_valid_request_id():
    client = TestClient(build())
    assert client.get("/probe").headers["X-Correlation-ID"]
    assert client.get("/nowhere").headers["X-Correlation-ID"]
    r = client.get("/probe", headers={"X-Request-ID": VALID_ID})
    assert r.headers["X-Correlation-ID"] == VALID_ID


def test_dependencies_apply_to_the_given_routers_only():
    app = build(dependencies=[Depends(require_sign_in)])
    client = TestClient(app)
    r = client.get("/probe")
    assert r.status_code == 401
    assert r.json()["code"] == "unauthenticated"
    assert r.json()["detail"] == "Sign-in failed."
    assert client.get("/health/live").status_code == 200


def test_without_dependencies_the_given_routers_are_open():
    assert TestClient(build()).get("/probe").status_code == 200


def test_the_service_names_the_app():
    assert build().title == "kanakku-test"


# --- Public routers -------------------------------------------------------------------


def public_router() -> APIRouter:
    router = APIRouter()

    @router.get("/health/public", operation_id="getPublicProbe")
    def get_public() -> dict[str, str]:
        return {"public": "ok"}

    return router


def test_public_routers_skip_the_dependencies():
    app = build(
        dependencies=[Depends(require_sign_in)], public_routers=[public_router()]
    )
    client = TestClient(app)
    assert client.get("/probe").status_code == 401
    r = client.get("/health/public")
    assert r.status_code == 200
    assert r.json() == {"public": "ok"}
    assert r.headers["X-Correlation-ID"]


def test_public_routers_document_only_their_own_responses():
    paths = build(public_routers=[public_router()]).openapi()["paths"]
    assert set(paths["/health/public"]["get"]["responses"]) == {"200"}


def test_without_public_routers_nothing_else_is_public():
    app = build(dependencies=[Depends(require_sign_in)])
    assert TestClient(app).get("/health/public").status_code == 404


# --- Slash redirects ------------------------------------------------------------------


@pytest.mark.parametrize(
    ("method", "path"),
    [("GET", "/probe/"), ("POST", "/items/"), ("GET", "/health/live/")],
)
def test_a_trailing_slash_is_not_found_and_never_redirected(method, path):
    # Behind the proxy the app sees http, so a redirect would point at http:// (and a
    # redirected request would reach the route by another URL). There is none.
    r = TestClient(build()).request(method, path, follow_redirects=False)
    assert r.status_code == 404
    assert "location" not in r.headers
    assert r.headers["content-type"] == PROBLEM_JSON


# --- OpenAPI --------------------------------------------------------------------------


def test_the_given_routers_document_the_problem_responses():
    paths = build().openapi()["paths"]
    for operation in (paths["/probe"]["get"], paths["/items"]["post"]):
        assert set(operation["responses"]) >= PROBLEM_STATUSES
        for status in PROBLEM_STATUSES:
            content = operation["responses"][status]["content"]
            assert content == {
                PROBLEM_JSON: {"schema": {"$ref": "#/components/schemas/Problem"}}
            }


def test_the_validation_response_is_the_problem_not_fastapis_default():
    schema = build().openapi()
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    assert "ValidationError" not in schema["components"]["schemas"]


def test_the_live_route_documents_only_its_success():
    schema = build().openapi()
    assert set(schema["paths"]["/health/live"]["get"]["responses"]) == {"200"}


def test_retry_after_is_documented_on_429_and_503():
    responses = build().openapi()["paths"]["/probe"]["get"]["responses"]
    for status in ("429", "503"):
        header = responses[status]["headers"]["Retry-After"]
        assert header["schema"] == {"type": "integer", "minimum": 0}


def test_the_problem_schemas_are_in_the_components_and_every_ref_resolves():
    schema = build().openapi()
    components = schema["components"]["schemas"]
    assert {"Problem", "FieldProblem"} <= set(components)
    problem = components["Problem"]
    assert set(problem["properties"]) == {
        "type",
        "title",
        "status",
        "code",
        "detail",
        "correlation_id",
        "errors",
    }
    assert set(problem["required"]) == {
        "type",
        "title",
        "status",
        "code",
        "correlation_id",
    }
    assert set(components["FieldProblem"]["properties"]) == {"loc", "code", "message"}
    prefix = "#/components/schemas/"
    for ref in refs(schema):
        assert ref.startswith(prefix) and ref.removeprefix(prefix) in components, ref


def test_the_schema_is_built_once_and_is_stable():
    app = build()
    assert app.openapi() == app.openapi()
    assert app.openapi() is app.openapi()


def test_problem_responses_are_not_shared_state():
    before = copy.deepcopy(PROBLEM_RESPONSES)
    build().openapi()
    assert before == PROBLEM_RESPONSES


@pytest.mark.parametrize("status", sorted(PROBLEM_STATUSES))
def test_each_problem_response_has_a_description(status):
    responses = build().openapi()["paths"]["/probe"]["get"]["responses"]
    assert responses[status]["description"]
