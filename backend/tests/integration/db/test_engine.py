"""`create_db_engine`: application name, hidden parameters, and pool pre-ping."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from kanakku.platform.db.engine import create_db_engine
from tests.integration.harness import role_url

API = "kanakku_api"


@pytest.fixture
def probe_engine(worker_db: str) -> Iterator[Engine]:
    engine = create_db_engine(
        role_url(API, worker_db), pool_size=1, application_name="kanakku-probe"
    )
    try:
        yield engine
    finally:
        engine.dispose()


def test_engine_sets_application_name(probe_engine):
    with probe_engine.connect() as c:
        assert c.scalar(text("select current_setting('application_name')")) == (
            "kanakku-probe"
        )


def test_engine_keeps_bound_values_out_of_errors(probe_engine):
    value = "probe-payee-7f3a"
    with probe_engine.connect() as c, pytest.raises(DBAPIError) as error:
        # Division by zero: the server message does not echo the value.
        c.execute(text("select length(cast(:value as text)) / 0"), {"value": value})
    assert value not in str(error.value)
    assert value not in repr(error.value)


def test_engine_replaces_a_terminated_pooled_connection(probe_engine, engine_for):
    with probe_engine.connect() as c:
        first_pid = c.scalar(text("select pg_backend_pid()"))

    # A role may terminate its own sessions. Wait up to 5 s for the backend to exit.
    with engine_for(API).connect() as c:
        assert c.scalar(
            text("select pg_terminate_backend(:pid, 5000)"), {"pid": first_pid}
        )

    # The pool hands out the same, now dead, connection. Pre-ping replaces it.
    with probe_engine.connect() as c:
        assert c.scalar(text("select pg_backend_pid()")) != first_pid
