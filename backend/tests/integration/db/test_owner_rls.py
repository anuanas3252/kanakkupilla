"""The owner policy that `apply_owner_rls` creates, on a real table, as kanakku_api
(SR-02, ARCHITECTURE 7.8).

The probe table lives in `ops`, the one module schema every runtime role may use, so
the test needs no schema grant.
"""

from collections.abc import Iterator
from uuid import UUID

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DataError, ProgrammingError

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
        c.execute(text("grant select, insert on ops.owner_rls_probe to kanakku_api"))
        # The migrator bypasses RLS, so it may seed rows for both owners.
        c.execute(INSERT, {"owner": OWNER_A, "label": "a"})
        c.execute(INSERT, {"owner": OWNER_B, "label": "b"})
    try:
        yield PROBE
    finally:
        with migrator_engine.begin() as c:
            c.execute(text("drop table ops.owner_rls_probe"))


@pytest.fixture
def api_session(worker_db: str) -> Iterator[Connection]:
    """A new kanakku_api session, in which `app.owner_id` has never been set."""
    engine = create_db_engine(
        role_url("kanakku_api", worker_db),
        pool_size=1,
        application_name="kanakku-test-owner-rls",
    )
    try:
        with engine.connect() as c:
            yield c
    finally:
        engine.dispose()


def test_apply_owner_rls_satisfies_the_guard(probe_table, migrator_engine):
    with migrator_engine.connect() as c:
        assert probe_table not in find_tables_without_forced_rls(c)


@pytest.mark.parametrize(("owner", "labels"), [(OWNER_A, ["a"]), (OWNER_B, ["b"])])
def test_owner_sees_only_own_rows(probe_table, api_session, owner, labels):
    api_session.execute(SET_OWNER, {"owner": str(owner)})
    assert api_session.scalars(LABELS).all() == labels


def test_unset_owner_sees_no_rows(probe_table, api_session):
    assert api_session.scalars(LABELS).all() == []


def test_owner_setting_ends_with_the_transaction(probe_table, api_session):
    api_session.execute(SET_OWNER, {"owner": str(OWNER_A)})
    api_session.rollback()
    # The setting now exists in the session with an empty value, and '' is not a
    # uuid: the policy fails closed with an error instead of showing rows.
    with pytest.raises(DataError) as error:
        api_session.scalars(LABELS).all()
    assert sqlstate_of(error.value) == "22P02"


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
    assert sqlstate_of(error.value) == "42501"
