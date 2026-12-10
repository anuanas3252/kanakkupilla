"""Fixtures for the integration tests against the kanakku-test stack (ruling G6).

`make test-int` creates the secrets, starts the stack, and runs these tests. To run
them by hand, start the stack with `make setup-secrets ENV=test` and
`make test-stack-up`, then run pytest from backend/.
"""

import base64
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from typing import Protocol

import pytest
from filelock import FileLock
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.engine import URL
from starlette.testclient import TestClient

from kanakku.kernel.clock import FixedClock
from kanakku.platform.config import Settings
from kanakku.platform.db import maintenance
from kanakku.platform.db.engine import create_db_engine
from kanakku.platform.db.uow import UowFactory, make_uow_factory
from kanakku.platform.security.crypto import Sealer
from kanakku.platform.security.session import SESSION_COOKIE
from tests.factories.identity import SeededOwner, seed_owner
from tests.integration.api_clients import (
    ORIGIN,
    SIGN_IN,
    TEST_APP_KEY,
    SignedIn,
    open_api_client,
    totp_code,
)
from tests.integration.harness import (
    ALEMBIC_INI,
    API_STATEMENT_TIMEOUT_MS,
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


@pytest.fixture(scope="session")
def sealer() -> Sealer:
    """A sealer with one fixed test key, version 1 (ruling G6).

    `tests.factories.identity.seed_owner` seals the TOTP secret with it, and the code
    under test opens the secret with the same sealer. `api_settings` gives the app the
    same key.
    """
    return Sealer({1: TEST_APP_KEY}, 1)


@pytest.fixture(scope="session")
def api_settings(worker_db: str, tmp_path_factory: pytest.TempPathFactory) -> Settings:
    """The API's settings for this worker's database, as kanakku_api (Task 18).

    The app key ring holds `TEST_APP_KEY` as version 1, the key of `sealer`. The
    secrets directory is an empty one of its own, so nothing is read from
    `/run/secrets`.
    """
    url = role_url("kanakku_api", worker_db)
    app_key = f"1:{base64.b64encode(TEST_APP_KEY).decode('ascii')}"
    return Settings(
        environment="test",
        public_origin=ORIGIN,
        db_host=url.host,
        db_port=url.port,
        db_name=worker_db,
        db_user="kanakku_api",
        db_password=SecretStr(url.password or ""),
        app_encryption_key=SecretStr(app_key),
        statement_timeout_ms=API_STATEMENT_TIMEOUT_MS,
        alembic_dir=ALEMBIC_INI.parent / "alembic",
        _secrets_dir=tmp_path_factory.mktemp("no-secrets"),
    )


@pytest.fixture
def owner(migrator_engine: Engine, sealer: Sealer) -> SeededOwner:
    """The single owner, seeded as the migrator (ruling G5) with the default login."""
    return seed_owner(migrator_engine, sealer)


@pytest.fixture
def api_client(api_settings: Settings, clock: FixedClock) -> Iterator[TestClient]:
    """A client of `build_app(api_settings, clock=clock)` (Task 18).

    Base URL `https://kanakku.test`; every request sends `Origin: https://kanakku.test`,
    and cookies are kept.
    """
    with open_api_client(api_settings, clock) as client:
        yield client


@pytest.fixture
def signed_in(
    api_client: TestClient, owner: SeededOwner, clock: FixedClock
) -> SignedIn:
    """`api_client` after a real TOTP sign-in of `owner` at the clock's time (Task 18).

    That uses up the TOTP step of `clock.now()`: a later TOTP sign-in in the same test
    must advance the clock by a step first.
    """
    response = api_client.post(
        SIGN_IN,
        json={
            "login": owner.login,
            "password": owner.password,
            "totp_code": totp_code(owner, clock),
        },
    )
    assert response.status_code == 200, response.text
    return SignedIn(
        client=api_client,
        owner=owner,
        csrf_token=response.json()["csrf_token"],
        session_token=api_client.cookies[SESSION_COOKIE],
    )


@pytest.fixture
def clock() -> FixedClock:
    """A clock that stands at 2026-12-10T10:00:00Z until the test advances it (Task 17).

    Code under test reads the time only from the clock it is given, so a test moves
    time with `clock.advance(...)`.
    """
    return FixedClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC))


class SetMaintenance(Protocol):
    def __call__(self, enabled: bool, reason: str | None = None) -> None: ...


@pytest.fixture
def set_maintenance(migrator_engine: Engine) -> SetMaintenance:
    """Turn maintenance mode on or off as the migrator (ruling G5) and commit (Task 17).

    `clean_db` turns it off again before the next test.
    """

    def set_flag(enabled: bool, reason: str | None = None) -> None:
        with migrator_engine.begin() as conn:
            maintenance.set_maintenance(conn, enabled=enabled, reason=reason)

    return set_flag


@pytest.fixture(autouse=True)
def clean_db(migrator_engine: Engine) -> None:
    """Before each test: empty every module table and turn maintenance mode off."""
    with migrator_engine.begin() as conn:
        reset_database(conn)
