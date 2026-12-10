"""Fixtures for the integration tests against the kanakku-test stack (ruling G6).

`make test-int` creates the secrets, starts the stack, and runs these tests. To run
them by hand, start the stack with `make setup-secrets ENV=test` and
`make test-stack-up`, then run pytest from backend/.
"""

from collections.abc import Callable, Iterator

import pytest
from filelock import FileLock
from sqlalchemy import Engine
from sqlalchemy.engine import URL

from kanakku.platform.db.engine import create_db_engine
from kanakku.platform.db.uow import UowFactory, make_uow_factory
from tests.integration.harness import (
    MIGRATOR,
    admin_url,
    build_template,
    create_worker_database,
    reset_database,
    role_url,
    worker_database_name,
)

# Enough for a test that holds two connections of one role at once.
TEST_POOL_SIZE = 2
TEMPLATE_LOCK_TIMEOUT_S = 300
# The API's statement timeout, the default of `Settings.statement_timeout_ms`.
API_STATEMENT_TIMEOUT_MS = 5000


@pytest.fixture(scope="session")
def pg_admin_url() -> URL:
    """The superuser URL of the test stack, from infra/secrets/test."""
    return admin_url()


@pytest.fixture(scope="session")
def worker_db(
    pg_admin_url: URL, tmp_path_factory: pytest.TempPathFactory, worker_id: str
) -> str:
    """The name of this worker's database, cloned from a freshly migrated template.

    Under xdist the first worker to take the lock builds `kanakku_template`; the
    others find the marker and only clone. The lock also keeps clones from running
    while the template is rebuilt. The base temp directory's parent is shared by the
    workers of one run only.
    """
    database = worker_database_name(worker_id)
    if worker_id == "master":
        build_template(pg_admin_url)
        create_worker_database(pg_admin_url, database)
        return database
    shared = tmp_path_factory.getbasetemp().parent
    with FileLock(shared / "kanakku_template.lock", timeout=TEMPLATE_LOCK_TIMEOUT_S):
        built = shared / "kanakku_template.built"
        if not built.exists():
            build_template(pg_admin_url)
            built.touch()
        create_worker_database(pg_admin_url, database)
    return database


@pytest.fixture(scope="session")
def engine_for(worker_db: str) -> Iterator[Callable[[str], Engine]]:
    """Return a function that gives one cached engine per role on `worker_db`."""
    engines: dict[str, Engine] = {}

    def engine_for_role(role: str) -> Engine:
        if role not in engines:
            engines[role] = create_db_engine(
                role_url(role, worker_db),
                pool_size=TEST_POOL_SIZE,
                application_name=f"kanakku-test-{role}",
            )
        return engines[role]

    yield engine_for_role
    for engine in engines.values():
        engine.dispose()


@pytest.fixture(scope="session")
def migrator_engine(engine_for: Callable[[str], Engine]) -> Engine:
    """The migrator engine, for fixtures that set up schema, seed, or act as admin."""
    return engine_for(MIGRATOR)


@pytest.fixture(scope="session")
def api_engine(engine_for: Callable[[str], Engine]) -> Engine:
    """The kanakku_api engine."""
    return engine_for("kanakku_api")


@pytest.fixture(scope="session")
def api_uow(api_engine: Engine) -> UowFactory:
    """Units of work on the kanakku_api engine, as the API opens them (Task 11).

    Call it with a principal from `tests.factories.principals`, or with None.
    """
    return make_uow_factory(api_engine, statement_timeout_ms=API_STATEMENT_TIMEOUT_MS)


@pytest.fixture(autouse=True)
def clean_db(migrator_engine: Engine) -> None:
    """Before each test: empty every module table and turn maintenance mode off."""
    with migrator_engine.begin() as conn:
        reset_database(conn)
