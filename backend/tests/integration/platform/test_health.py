"""`GET /health/ready` against the real test database, as `kanakku_api`."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine
from starlette.testclient import TestClient

from kanakku.platform.db import maintenance
from kanakku.platform.db.engine import create_db_engine
from kanakku.platform.db.maintenance import alembic_head
from kanakku.platform.web.app import create_app
from kanakku.platform.web.health import build_ready_router
from tests.integration.harness import ALEMBIC_INI, role_url

ALEMBIC_DIR = ALEMBIC_INI.parent / "alembic"
READY_PATH = "/health/ready"
UNREACHABLE_PORT = 1


@pytest.fixture(scope="module")
def expected_head() -> str:
    return alembic_head(ALEMBIC_DIR)


def ready_client(engine: Engine, expected_head: str) -> TestClient:
    router = build_ready_router(engine=engine, expected_head=expected_head)
    return TestClient(create_app(service="test", routers=[router]))


def enable_maintenance(migrator_engine: Engine) -> None:
    with migrator_engine.begin() as conn:
        maintenance.set_maintenance(conn, enabled=True, reason="restoring a backup")


@pytest.fixture
def probe_engine(worker_db: str) -> Iterator[Engine]:
    """A `kanakku_api` engine of its own, so a test can look at its pool."""
    engine = create_db_engine(
        role_url("kanakku_api", worker_db),
        pool_size=1,
        application_name="kanakku-test-ready",
    )
    yield engine
    engine.dispose()


@pytest.fixture
def unreachable_engine(worker_db: str) -> Iterator[Engine]:
    """An engine for a port where nothing listens."""
    url = role_url("kanakku_api", worker_db).set(port=UNREACHABLE_PORT)
    engine = create_db_engine(
        url, pool_size=1, application_name="kanakku-test-unreachable"
    )
    yield engine
    engine.dispose()


def test_ready_when_migrated(api_engine, expected_head):
    response = ready_client(api_engine, expected_head).get(READY_PATH)
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}


def test_ready_reports_maintenance(api_engine, migrator_engine, expected_head):
    enable_maintenance(migrator_engine)
    response = ready_client(api_engine, expected_head).get(READY_PATH)
    assert response.status_code == 200
    # The reason stays in the database. The probe is public. The autouse clean_db
    # fixture turns the flag off again before the next test.
    assert response.json() == {"status": "maintenance"}


def test_not_ready_when_database_unreachable(unreachable_engine, expected_head):
    response = ready_client(unreachable_engine, expected_head).get(READY_PATH)
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": False, "migrations": False},
    }
    # No host, port, or driver message reaches the caller.
    assert "127.0.0.1" not in response.text


def test_not_ready_when_head_differs(api_engine):
    response = ready_client(api_engine, "9999").get(READY_PATH)
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": True, "migrations": False},
    }


def test_not_ready_wins_over_maintenance(api_engine, migrator_engine):
    enable_maintenance(migrator_engine)
    response = ready_client(api_engine, "9999").get(READY_PATH)
    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_probe_returns_its_connection(probe_engine, migrator_engine, expected_head):
    client = ready_client(probe_engine, expected_head)
    assert client.get(READY_PATH).status_code == 200
    assert probe_engine.pool.checkedout() == 0

    enable_maintenance(migrator_engine)
    assert client.get(READY_PATH).json() == {"status": "maintenance"}
    assert probe_engine.pool.checkedout() == 0

    # A failed check must not keep the connection either.
    mismatch = ready_client(probe_engine, "9999")
    assert mismatch.get(READY_PATH).status_code == 503
    assert probe_engine.pool.checkedout() == 0
