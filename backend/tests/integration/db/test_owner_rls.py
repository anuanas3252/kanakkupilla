"""The owner policy that `apply_owner_rls` creates, on a real table, as kanakku_api
(SR-02, ARCHITECTURE 7.8).

The probe table lives in `ops`, the one module schema every runtime role may use, so
the test needs no schema grant.

A pooled session that set `app.owner_id` in one transaction reads it back as '' in the
next. By the controller ruling the policy turns '' into NULL with NULLIF, so such a
session without a principal sees and changes no rows, and cannot insert, instead of
failing on the uuid cast. The `reused_session` tests check exactly that case.
"""

from collections.abc import Iterator
from uuid import UUID

import psycopg
import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import ProgrammingError

from kanakku.platform.db.engine import create_db_engine
from kanakku.platform.db.migration_helpers import apply_owner_rls
from tests.integration.db.guards import find_tables_without_forced_rls
from tests.integration.harness import role_url, sqlstate_of

PROBE = "ops.owner_rls_probe"
OWNER_A = UUID("01900000-0000-7000-8000-00000000000a")
OWNER_B = UUID("01900000-0000-7000-8000-00000000000b")
SET_OWNER = text("select set_config('app.owner_id', :owner, true)")
LABELS = text("select label from ops.owner_rls_probe order by label")
INSERT = text(
    "insert into ops.owner_rls_probe (owner_id, label) values (:owner, :label)"
)
BACKEND_PID = text("select pg_backend_pid()")
OWNER_SETTING = text("select current_setting('app.owner_id', true)")
WRITES = {
    "update": text("update ops.owner_rls_probe set label = 'x'"),
    "delete": text("delete from ops.owner_rls_probe"),
}
CROSS_OWNER_WRITES = {
    "update": text(
        "update ops.owner_rls_probe set label = 'x' where owner_id = :other"
    ),
    "delete": text("delete from ops.owner_rls_probe where owner_id = :other"),
}
MOVE_TO_OTHER_OWNER = text(
    "update ops.owner_rls_probe set owner_id = :other where owner_id = :own"
)
ALL_ROWS = text("select owner_id, label from ops.owner_rls_probe order by label")


@pytest.fixture
def probe_table(migrator_engine: Engine) -> Iterator[str]:
    """`PROBE` under owner RLS, with one row each for owners A and B."""
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "create table ops.owner_rls_probe (owner_id uuid not null, label text)"
            )
        )
        apply_owner_rls(Operations(MigrationContext.configure(c)), PROBE)
        c.execute(
            text(
                "grant select, insert, update, delete on ops.owner_rls_probe"
                " to kanakku_api"
            )
        )
        # The migrator bypasses RLS, so it may seed rows for both owners.
        c.execute(INSERT, {"owner": OWNER_A, "label": "a"})
        c.execute(INSERT, {"owner": OWNER_B, "label": "b"})
    try:
        yield PROBE
    finally:
        with migrator_engine.begin() as c:
            c.execute(text("drop table ops.owner_rls_probe"))


@pytest.fixture
def api_pool(worker_db: str) -> Iterator[Engine]:
    """A new kanakku_api engine with one pooled session, reused by each checkout."""
    engine = create_db_engine(
        role_url("kanakku_api", worker_db),
        pool_size=1,
        application_name="kanakku-test-owner-rls",
    )
    try:
        yield engine
    finally:
        engine.dispose()


@pytest.fixture
def api_session(api_pool: Engine) -> Iterator[Connection]:
    """A new kanakku_api session, in which `app.owner_id` has never been set."""
    with api_pool.connect() as c:
        yield c


def _use_as_owner_a(pool: Engine) -> int:
    """Commit one transaction as owner A on the pooled session. Return its pid."""
    with pool.connect() as c:
        c.execute(SET_OWNER, {"owner": str(OWNER_A)})
        assert c.scalars(LABELS).all() == ["a"]
        pid = c.scalar(BACKEND_PID)
        c.commit()
    assert isinstance(pid, int)
    return pid


def _reuse(pool: Engine, pid: int) -> Connection:
    """Check the session out again, with no principal, and prove that it is reused."""
    c = pool.connect()
    assert c.scalar(BACKEND_PID) == pid
    assert c.scalar(OWNER_SETTING) == ""
    return c


def _assert_rls_violation(error: pytest.ExceptionInfo[ProgrammingError]) -> None:
    """The error is the owner policy's WITH CHECK, not a missing grant (also 42501)."""
    assert sqlstate_of(error.value) == "42501"
    orig = error.value.orig
    assert isinstance(orig, psycopg.Error)
    assert "row-level security" in (orig.diag.message_primary or "")


def test_apply_owner_rls_satisfies_the_guard(probe_table, migrator_engine):
    with migrator_engine.connect() as c:
        assert probe_table not in find_tables_without_forced_rls(c)


@pytest.mark.parametrize(("owner", "labels"), [(OWNER_A, ["a"]), (OWNER_B, ["b"])])
def test_owner_sees_only_own_rows(probe_table, api_session, owner, labels):
    api_session.execute(SET_OWNER, {"owner": str(owner)})
    assert api_session.scalars(LABELS).all() == labels


def test_unset_owner_sees_no_rows(probe_table, api_session):
    assert api_session.scalars(LABELS).all() == []


def test_reused_session_without_principal_sees_no_rows(probe_table, api_pool):
    pid = _use_as_owner_a(api_pool)
    with _reuse(api_pool, pid) as c:
        assert c.scalars(LABELS).all() == []


@pytest.mark.parametrize("statement", WRITES.values(), ids=WRITES.keys())
def test_reused_session_without_principal_changes_no_rows(
    probe_table, api_pool, statement
):
    pid = _use_as_owner_a(api_pool)
    with _reuse(api_pool, pid) as c:
        assert c.execute(statement).rowcount == 0


def test_reused_session_without_principal_cannot_insert(probe_table, api_pool):
    pid = _use_as_owner_a(api_pool)
    with _reuse(api_pool, pid) as c, pytest.raises(ProgrammingError) as error:
        c.execute(INSERT, {"owner": OWNER_A, "label": "x"})
    _assert_rls_violation(error)


def test_owner_inserts_own_row(probe_table, api_session):
    api_session.execute(SET_OWNER, {"owner": str(OWNER_A)})
    api_session.execute(INSERT, {"owner": OWNER_A, "label": "a2"})
    assert api_session.scalars(LABELS).all() == ["a", "a2"]


@pytest.mark.parametrize("current", [OWNER_A, None], ids=["other_owner", "unset"])
def test_insert_for_another_owner_is_rejected(probe_table, api_session, current):
    if current is not None:
        api_session.execute(SET_OWNER, {"owner": str(current)})
    with pytest.raises(ProgrammingError) as error:
        api_session.execute(INSERT, {"owner": OWNER_B, "label": "x"})
    _assert_rls_violation(error)


@pytest.mark.parametrize(
    "statement", CROSS_OWNER_WRITES.values(), ids=CROSS_OWNER_WRITES.keys()
)
def test_owner_cannot_change_another_owners_rows(
    probe_table, api_session, migrator_engine, statement
):
    api_session.execute(SET_OWNER, {"owner": str(OWNER_A)})
    assert api_session.execute(statement, {"other": OWNER_B}).rowcount == 0
    api_session.commit()
    with migrator_engine.connect() as c:
        assert c.execute(ALL_ROWS).all() == [(OWNER_A, "a"), (OWNER_B, "b")]


def test_owner_cannot_move_own_row_to_another_owner(probe_table, api_session):
    api_session.execute(SET_OWNER, {"owner": str(OWNER_A)})
    with pytest.raises(ProgrammingError) as error:
        api_session.execute(MOVE_TO_OTHER_OWNER, {"other": OWNER_B, "own": OWNER_A})
    _assert_rls_violation(error)
