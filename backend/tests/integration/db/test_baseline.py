"""Migration 0001 and the per-database ACLs of the test databases.

0001 creates the module schemas, the `ops.maintenance` row, and the grants that let
the runtime roles read it and `public.alembic_version`. The database ACL (no PUBLIC
access, CONNECT without TEMPORARY for the seven roles) comes from
`infra/postgres/init/sql/database-acl.sql`, which the init script applies to `kanakku`
and the harness applies to the template and to every per-worker clone.
"""

import secrets
from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql
from sqlalchemy import URL, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from kanakku.platform.db.schema import RUNTIME_ROLES, SCHEMAS
from tests.integration.harness import (
    BACKUP,
    MIGRATOR,
    TEMPLATE_DB,
    admin_connection,
    psycopg_params,
    reset_database,
    sqlstate_of,
)

API_SCHEMAS = frozenset({"identity", "audit", "ops"})
DATABASE_PRIVILEGES = ("CONNECT", "TEMPORARY", "CREATE")


def _schemas_with(conn, role: str, privilege: str) -> set[str]:
    rows = conn.scalars(
        text(
            "select s from unnest(cast(:schemas as text[])) as s"
            " where has_schema_privilege(:role, s, :privilege)"
        ),
        {"schemas": [*SCHEMAS, "public"], "role": role, "privilege": privilege},
    )
    return set(rows)


def test_all_module_schemas_exist(migrator_engine):
    with migrator_engine.connect() as c:
        names = set(
            c.scalars(text("select schema_name from information_schema.schemata"))
        )
    assert set(SCHEMAS) <= names


def test_migrator_owns_exactly_the_module_schemas(migrator_engine):
    with migrator_engine.connect() as c:
        owned = set(
            c.scalars(
                text(
                    "select nspname from pg_catalog.pg_namespace"
                    " where nspowner = cast(:owner as regrole)"
                ),
                {"owner": MIGRATOR},
            )
        )
    assert owned == set(SCHEMAS)


@pytest.mark.parametrize("role", RUNTIME_ROLES)
def test_runtime_role_reads_alembic_version(engine_for, role):
    with engine_for(role).connect() as c:
        assert (
            c.scalar(text("select version_num from public.alembic_version")) is not None
        )


@pytest.mark.parametrize("role", RUNTIME_ROLES)
def test_maintenance_row_exists_and_is_off(engine_for, role):
    with engine_for(role).connect() as c:
        assert c.execute(text("select enabled from ops.maintenance")).all() == [
            (False,)
        ]


@pytest.mark.parametrize("role", RUNTIME_ROLES)
def test_runtime_role_cannot_change_maintenance(engine_for, role):
    with engine_for(role).connect() as c, pytest.raises(ProgrammingError) as error:
        c.execute(text("update ops.maintenance set enabled = true"))
    assert sqlstate_of(error.value) == "42501"


@pytest.mark.parametrize(
    ("statement", "sqlstate"),
    [
        # A second row with the default key: unique_violation.
        ("insert into ops.maintenance default values", "23505"),
        # Any other key: check_violation.
        ("insert into ops.maintenance (singleton) values (false)", "23514"),
    ],
    ids=["second_row", "other_key"],
)
def test_maintenance_has_exactly_one_row(migrator_engine, statement, sqlstate):
    with migrator_engine.connect() as c, pytest.raises(IntegrityError) as error:
        c.execute(text(statement))
    assert sqlstate_of(error.value) == sqlstate


@pytest.mark.parametrize("role", RUNTIME_ROLES)
def test_runtime_role_schema_usage_matches_grants(migrator_engine, role):
    expected = {*API_SCHEMAS, "public"} if role == "kanakku_api" else {"ops", "public"}
    with migrator_engine.connect() as c:
        assert _schemas_with(c, role, "USAGE") == expected
        assert _schemas_with(c, role, "CREATE") == set()


def test_public_has_no_schema_privileges(migrator_engine):
    with migrator_engine.connect() as c:
        assert _schemas_with(c, "public", "USAGE") == set()
        assert _schemas_with(c, "public", "CREATE") == set()


@pytest.mark.parametrize("database", ["kanakku", TEMPLATE_DB, "worker"])
def test_database_acl_grants_connect_only(migrator_engine, worker_db, database):
    name = worker_db if database == "worker" else database
    grantees = ("public", *RUNTIME_ROLES, BACKUP)
    with migrator_engine.connect() as c:
        granted = {
            grantee: {
                privilege
                for privilege in DATABASE_PRIVILEGES
                if c.scalar(
                    text("select has_database_privilege(:grantee, :db, :privilege)"),
                    {"grantee": grantee, "db": name, "privilege": privilege},
                )
            }
            for grantee in grantees
        }
    assert granted == {
        "public": set(),
        **{role: {"CONNECT"} for role in (*RUNTIME_ROLES, BACKUP)},
    }


@pytest.mark.parametrize("database", ["postgres", "template1"])
def test_no_role_may_use_the_maintenance_databases(migrator_engine, database):
    """10-roles.sh step 8 revokes PUBLIC's CONNECT and TEMPORARY there."""
    grantees = ("public", MIGRATOR, *RUNTIME_ROLES, BACKUP)
    with migrator_engine.connect() as c:
        granted = {
            (grantee, privilege)
            for grantee in grantees
            for privilege in DATABASE_PRIVILEGES
            if c.scalar(
                text("select has_database_privilege(:grantee, :db, :privilege)"),
                {"grantee": grantee, "db": database, "privilege": privilege},
            )
        }
    assert granted == set()


@pytest.mark.parametrize("role", RUNTIME_ROLES)
def test_runtime_role_cannot_create_temp_table(engine_for, role):
    with engine_for(role).connect() as c, pytest.raises(ProgrammingError) as error:
        c.execute(text("create temporary table temp_probe (x int)"))
    assert sqlstate_of(error.value) == "42501"


@pytest.fixture
def role_without_grants(pg_admin_url: URL, worker_id: str) -> Iterator[tuple[str, str]]:
    """A login role that holds only what PUBLIC holds. Yields (name, password).

    A cluster-wide admin action, so it uses the superuser; the name is per worker.
    """
    role = f"kanakku_probe_{worker_id}"
    password = secrets.token_urlsafe(32)
    with admin_connection(pg_admin_url, "postgres") as conn:
        conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
        conn.execute(
            sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password)
            )
        )
    try:
        yield role, password
    finally:
        with admin_connection(pg_admin_url, "postgres") as conn:
            conn.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))


def test_public_cannot_connect_to_worker_database(
    pg_admin_url, worker_db, role_without_grants
):
    user, password = role_without_grants
    params = psycopg_params(pg_admin_url, worker_db) | {
        "user": user,
        "password": password,
    }
    # The password is right, so the failure is the missing CONNECT privilege.
    denied = "permission denied for database"
    with pytest.raises(psycopg.OperationalError, match=denied):
        psycopg.connect(**params)


def test_reset_database_empties_new_tables_and_turns_maintenance_off(migrator_engine):
    with migrator_engine.begin() as c:
        c.execute(
            text(
                "create table ledger.reset_probe"
                " (id bigint generated always as identity, label text)"
            )
        )
        c.execute(text("insert into ledger.reset_probe (label) values ('a'), ('b')"))
        c.execute(text("update ops.maintenance set enabled = true, reason = 'probe'"))
    try:
        with migrator_engine.begin() as c:
            reset_database(c)

        with migrator_engine.begin() as c:
            assert c.scalar(text("select count(*) from ledger.reset_probe")) == 0
            state = c.execute(text("select enabled, reason from ops.maintenance"))
            assert state.all() == [(False, None)]
            new_id = c.scalar(
                text("insert into ledger.reset_probe (label) values ('c') returning id")
            )
            assert new_id == 1
    finally:
        with migrator_engine.begin() as c:
            c.execute(text("drop table ledger.reset_probe"))


def test_reset_database_restores_a_deleted_maintenance_row(migrator_engine):
    with migrator_engine.begin() as c:
        c.execute(text("delete from ops.maintenance"))

    with migrator_engine.begin() as c:
        reset_database(c)

    with migrator_engine.connect() as c:
        state = c.execute(text("select enabled, reason from ops.maintenance"))
        assert state.all() == [(False, None)]
