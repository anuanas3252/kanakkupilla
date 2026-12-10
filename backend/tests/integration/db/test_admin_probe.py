"""`admin_probe` never commits: its superuser changes reach the shared cluster, so they
must always roll back."""

import pytest
from psycopg import sql
from sqlalchemy import text

from tests.integration.harness import admin_connection, admin_probe

PROBE = "commit_probe"


@pytest.fixture
def drop_probe(pg_admin_url, worker_db):
    """Drop the probe table afterwards in case a commit got through."""
    yield
    with admin_connection(pg_admin_url, worker_db) as conn:
        conn.execute(
            sql.SQL("DROP TABLE IF EXISTS {}").format(sql.Identifier("ledger", PROBE))
        )


def _probe_exists(migrator_engine) -> bool:
    with migrator_engine.connect() as c:
        return c.scalar(text("select to_regclass('ledger.commit_probe')")) is not None


def test_admin_probe_refuses_commit(
    pg_admin_url, worker_db, migrator_engine, drop_probe
):
    with admin_probe(pg_admin_url, worker_db) as c:
        c.execute(text("create table ledger.commit_probe (x int)"))
        with pytest.raises(RuntimeError, match="never commits"):
            c.commit()
    assert not _probe_exists(migrator_engine)


@pytest.mark.parametrize(
    "statement", ["commit", "  COMMIT AND CHAIN", "End", "prepare transaction 'p'"]
)
def test_admin_probe_refuses_commit_statement(
    pg_admin_url, worker_db, migrator_engine, drop_probe, statement
):
    with admin_probe(pg_admin_url, worker_db) as c:
        c.execute(text("create table ledger.commit_probe (x int)"))
        with pytest.raises(RuntimeError, match="never commits"):
            c.execute(text(statement))
    assert not _probe_exists(migrator_engine)


def test_admin_probe_rolls_back_on_exit(
    pg_admin_url, worker_db, migrator_engine, drop_probe
):
    with admin_probe(pg_admin_url, worker_db) as c:
        c.execute(text("create table ledger.commit_probe (x int)"))
    assert not _probe_exists(migrator_engine)
