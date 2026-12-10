"""The readiness probe catches database errors and nothing else, and says nothing about
them. These tests need no PostgreSQL: SQLite stands in for a reachable database whose
`public.alembic_version` cannot be read."""

from typing import cast

import pytest
from sqlalchemy import Engine, create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import StaticPool
from starlette.testclient import TestClient

from kanakku.platform.web.app import create_app
from kanakku.platform.web.health import build_ready_router

READY_PATH = "/health/ready"
SECRET_DETAIL = "connection to db.internal.example (10.9.8.7) failed, password=hunter2"


class FailingEngine:
    """An engine whose `connect` raises `error`."""

    def __init__(self, error: Exception) -> None:
        self.error = error

    def connect(self):
        raise self.error


def client_for(engine: object, expected_head: str = "0001") -> TestClient:
    router = build_ready_router(
        engine=cast(Engine, engine), expected_head=expected_head
    )
    return TestClient(create_app(service="test", routers=[router]))


def test_database_error_message_never_reaches_the_response():
    error = OperationalError("SELECT 1", None, Exception(SECRET_DETAIL))
    response = client_for(FailingEngine(error)).get(READY_PATH)
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": False, "migrations": False},
    }
    assert "hunter2" not in response.text
    assert "10.9.8.7" not in response.text


def test_programming_errors_are_not_swallowed():
    client = client_for(FailingEngine(RuntimeError("bug")))
    with pytest.raises(RuntimeError, match="bug"):
        client.get(READY_PATH)


def test_unreadable_version_table_means_migrations_not_current():
    # One shared connection, so `dispose` closes it even though the route runs in a
    # worker thread.
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    try:
        response = client_for(engine).get(READY_PATH)
    finally:
        engine.dispose()
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": True, "migrations": False},
    }
