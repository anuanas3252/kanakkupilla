"""The integration harness: test-stack URLs, the template and per-worker databases, and
the reset that runs before each test (TEST 4.1, ruling G6).

Only the harness connects as the superuser. Fixtures may use the migrator for setup
and admin actions; a test of a runtime path connects as that runtime role (ruling G5).

Each pytest-xdist worker gets its own database, cloned from `kanakku_template`, which
holds the migrations at head. `CREATE DATABASE ... TEMPLATE` copies the schemas and
their ACLs but not the database ACL, so the harness applies
`infra/postgres/init/sql/database-acl.sql`, the file the init script applies to
`kanakku`, to the template and to every clone.
"""

import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Final

import psycopg
from alembic import command
from alembic.config import Config
from psycopg import sql
from psycopg.rows import TupleRow
from sqlalchemy import Connection, create_engine, event, text
from sqlalchemy.engine import URL
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool

from kanakku.platform.db.schema import RUNTIME_ROLES, SCHEMAS

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
ALEMBIC_INI: Final = REPO_ROOT / "backend" / "alembic.ini"
SECRETS_DIR: Final = REPO_ROOT / "infra" / "secrets" / "test"
DATABASE_ACL_SQL: Final = (
    REPO_ROOT / "infra" / "postgres" / "init" / "sql" / "database-acl.sql"
)

HOST: Final = "127.0.0.1"
PORT_VARIABLE: Final = "KANAKKU_TEST_PG_PORT"
DEFAULT_PORT: Final = 55432
DRIVER: Final = "postgresql+psycopg"
SUPERUSER: Final = "postgres"
MIGRATOR: Final = "kanakku_migrator"
BACKUP: Final = "kanakku_backup"
LOGIN_ROLES: Final = (MIGRATOR, *RUNTIME_ROLES, BACKUP)
TEMPLATE_DB: Final = "kanakku_template"
HARNESS_APPLICATION: Final = "kanakku-test-harness"
# The API's statement timeout, the default of `Settings.statement_timeout_ms`. The
# `api_uow` fixture opens its units of work with it.
API_STATEMENT_TIMEOUT_MS: Final = 5000
# xdist names workers gw0, gw1, ...; without xdist the id is "master".
_WORKER_ID: Final = re.compile(r"[a-z0-9]{1,32}")
# A lock wait that would hang the run fails it instead.
_LOCK_TIMEOUT: Final = "5s"
# admin_probe refuses Connection.commit() and these statements, which commit too.
_COMMIT_STATEMENT: Final = re.compile(
    r"\s*(?:commit|end|prepare\s+transaction)\b", re.IGNORECASE
)
_PROBE_NEVER_COMMITS: Final = "admin_probe never commits: the cluster is shared"

_TABLES_IN_SCHEMAS: Final = text(
    """
    SELECT n.nspname, c.relname
    FROM pg_catalog.pg_class AS c
    JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
    WHERE n.nspname = ANY (:schemas)
      AND c.relkind IN ('r', 'p')
      AND NOT c.relispartition
    ORDER BY n.nspname, c.relname
    """
)


def _secret(name: str) -> str:
    path = SECRETS_DIR / name
    if not path.is_file():
        message = f"{path} is missing: run `make setup-secrets ENV=test`"
        raise RuntimeError(message)
    # The init script reads the file with $(<file), which drops trailing newlines.
    value = path.read_text(encoding="ascii").rstrip("\n")
    if not value:
        message = f"{path} is empty"
        raise RuntimeError(message)
    return value


def _port() -> int:
    return int(os.environ.get(PORT_VARIABLE, DEFAULT_PORT))


def admin_url() -> URL:
    """The superuser URL for the `postgres` database of the test stack."""
    return URL.create(
        DRIVER,
        username=SUPERUSER,
        password=_secret("pg_superuser_password"),
        host=HOST,
        port=_port(),
        database="postgres",
    )


def role_url(role: str, database: str) -> URL:
    """The URL for `role` on `database`, with the password from infra/secrets/test."""
    if role not in LOGIN_ROLES:
        message = f"not a kanakku login role: {role!r}"
        raise ValueError(message)
    return URL.create(
        DRIVER,
        username=role,
        password=_secret(f"pg_{role}_password"),
        host=HOST,
        port=_port(),
        database=database,
    )


def worker_database_name(worker_id: str) -> str:
    if not _WORKER_ID.fullmatch(worker_id):
        message = f"unexpected xdist worker id: {worker_id!r}"
        raise ValueError(message)
    return f"kanakku_test_{worker_id}"


def psycopg_params(url: URL, database: str) -> dict[str, Any]:
    """Keyword arguments for `psycopg.connect` from a SQLAlchemy URL."""
    return {
        "host": url.host,
        "port": url.port,
        "user": url.username,
        "password": url.password,
        "dbname": database,
        "application_name": HARNESS_APPLICATION,
    }


@contextmanager
def admin_connection(url: URL, database: str) -> Iterator[psycopg.Connection[TupleRow]]:
    """An autocommit connection, for statements such as CREATE DATABASE."""
    with psycopg.connect(**psycopg_params(url, database), autocommit=True) as conn:
        yield conn


def _refuse_commit(_conn: Connection) -> None:
    raise RuntimeError(_PROBE_NEVER_COMMITS)


def _refuse_commit_statement(
    _conn: Connection,
    _cursor: Any,
    statement: str,
    _parameters: Any,
    _context: Any,
    _executemany: bool,
) -> None:
    if _COMMIT_STATEMENT.match(statement):
        raise RuntimeError(_PROBE_NEVER_COMMITS)


@contextmanager
def admin_probe(admin: URL, database: str) -> Iterator[Connection]:
    """A superuser connection to `database` whose transaction always rolls back.

    For guard tests that must create a state only a superuser can create, such as an
    object owned by a runtime role or a role with a dangerous attribute. Roles are
    cluster-wide and other workers share the cluster, so nothing done here may commit:
    `commit()`, and a statement that starts with COMMIT, END or PREPARE TRANSACTION,
    raise `RuntimeError` before they reach the server.
    """
    engine = create_engine(
        admin.set(database=database),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={"application_name": HARNESS_APPLICATION},
    )
    event.listen(engine, "commit", _refuse_commit)
    event.listen(engine, "before_cursor_execute", _refuse_commit_statement)
    try:
        with engine.connect() as conn:
            try:
                yield conn
            finally:
                conn.rollback()
    finally:
        engine.dispose()


def apply_database_acl(admin: URL, database: str) -> None:
    """Run the shared database ACL file in `database`, in one transaction."""
    acl = DATABASE_ACL_SQL.read_bytes()
    with psycopg.connect(**psycopg_params(admin, database)) as conn:
        conn.execute(acl)


def build_template(admin: URL) -> None:
    """Drop and recreate `kanakku_template`, then migrate it to head as the migrator."""
    template = sql.Identifier(TEMPLATE_DB)
    with admin_connection(admin, "postgres") as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(template)
        )
        conn.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(
                template, sql.Identifier(MIGRATOR)
            )
        )
    apply_database_acl(admin, TEMPLATE_DB)
    config = Config(ALEMBIC_INI)
    config.attributes["url"] = role_url(MIGRATOR, TEMPLATE_DB)
    command.upgrade(config, "head")


def create_worker_database(admin: URL, database: str) -> None:
    """Drop `database` if it exists, clone it from the template, and apply the ACL."""
    name = sql.Identifier(database)
    with admin_connection(admin, "postgres") as conn:
        conn.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(name))
        conn.execute(
            sql.SQL("CREATE DATABASE {} TEMPLATE {} OWNER {}").format(
                name, sql.Identifier(TEMPLATE_DB), sql.Identifier(MIGRATOR)
            )
        )
    apply_database_acl(admin, database)


def give_up_on_locks(conn: Connection) -> None:
    """Make the open transaction of `conn` fail on a lock wait instead of hanging.

    A test seam that writes as the migrator from inside a request, while the request's
    own transaction is open, calls it first: if the code under test regresses and holds
    the row the seam writes, PostgreSQL cannot see that the two wait for each other
    (the wait passes through Python), and the run would hang. Run it in a transaction.
    """
    conn.execute(
        text("SELECT set_config('lock_timeout', :timeout, true)"),
        {"timeout": _LOCK_TIMEOUT},
    )


def reset_database(conn: Connection) -> None:
    """Empty every table in the module schemas and turn maintenance mode off.

    The table list comes from the catalog at call time, so tables that later
    migrations (or a test) create are emptied too. `public.alembic_version` is not in
    a module schema, so it keeps its row. Run it as the migrator, in a transaction.
    """
    conn.execute(
        text("SELECT set_config('lock_timeout', :timeout, true)"),
        {"timeout": _LOCK_TIMEOUT},
    )
    tables = conn.execute(_TABLES_IN_SCHEMAS, {"schemas": list(SCHEMAS)}).all()
    if tables:
        names = sql.SQL(", ").join(sql.Identifier(*table) for table in tables)
        truncate = sql.SQL("TRUNCATE {} RESTART IDENTITY CASCADE").format(names)
        # psycopg composes the quoted identifiers; SQLAlchemy's text() cannot.
        cursor = conn.connection.cursor()
        try:
            cursor.execute(truncate)
        finally:
            cursor.close()
    conn.execute(
        text("INSERT INTO ops.maintenance (enabled, reason) VALUES (false, NULL)")
    )


def sqlstate_of(error: DBAPIError) -> str | None:
    """The SQLSTATE of the driver error behind a SQLAlchemy error (ruling G7)."""
    orig = error.orig
    return orig.sqlstate if isinstance(orig, psycopg.Error) else None
