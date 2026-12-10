"""The audit writer and `audit.events` (AUD-01, AUD-02, SR-02, SR-06, AD-10).

Runtime paths run as kanakku_api through `api_uow` (Task 11). The admin CLI runs as
kanakku_migrator (ARCHITECTURE 11.4), so its path, a unit of work with no principal and
an explicit owner, uses the migrator engine (ruling G5). Rows are read back as the
migrator, which bypasses RLS and so sees the rows of every owner.
"""

from collections.abc import Iterator
from typing import Any, NamedTuple
from uuid import UUID

import psycopg
import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError, ProgrammingError

from kanakku.kernel.ids import new_id
from kanakku.platform.audit import write_audit
from kanakku.platform.db.uow import UnitOfWork
from kanakku.platform.telemetry.correlation import (
    correlation_id_var,
    current_correlation_id,
)
from tests.factories.principals import principal_for_tests
from tests.integration.db.guards import find_tables_without_forced_rls
from tests.integration.harness import (
    API_STATEMENT_TIMEOUT_MS,
    MIGRATOR,
    sqlstate_of,
)

# Any positive timeout; the CLI's own value belongs to Task 16.
CLI_STATEMENT_TIMEOUT_MS = 30_000
ROWS = text(
    "select id, owner_id, actor, action, object_type, object_id, result,"
    " correlation_id, details, occurred_at"
    " from audit.events order by occurred_at, id"
)
OWNERS_AND_ACTIONS = text("select owner_id, action from audit.events order by action")
SET_OWNER = text("select set_config('app.owner_id', :owner, true)")
RAW_INSERT = text(
    "insert into audit.events (id, owner_id, actor, action, result)"
    " values (:id, :owner, :actor, :action, :result)"
)
GRANTS = text(
    """
    select coalesce(r.rolname, 'PUBLIC'), a.privilege_type
    from pg_catalog.pg_class as c
    cross join lateral aclexplode(c.relacl) as a
    left join pg_catalog.pg_roles as r on r.oid = a.grantee
    where c.oid = 'audit.events'::regclass and a.grantee <> c.relowner
    """
)
COLUMN_GRANTS = text(
    "select attname from pg_catalog.pg_attribute"
    " where attrelid = 'audit.events'::regclass and attacl is not null"
)
TABLE_OWNER = text(
    "select pg_get_userbyid(relowner) from pg_catalog.pg_class"
    " where oid = 'audit.events'::regclass"
)
INDEXES = text(
    "select indexdef from pg_catalog.pg_indexes"
    " where schemaname = 'audit' and tablename = 'events'"
)
COLUMNS = text(
    """
    select column_name, data_type, is_nullable, column_default
    from information_schema.columns
    where table_schema = 'audit' and table_name = 'events'
    order by ordinal_position
    """
)


class Owners(NamedTuple):
    a: UUID
    b: UUID


@pytest.fixture
def owners() -> Owners:
    return Owners(a=new_id(), b=new_id())


@pytest.fixture(autouse=True)
def correlation_id() -> Iterator[str]:
    """A known correlation ID in the context, as the middleware sets one per request."""
    value = str(new_id())
    token = correlation_id_var.set(value)
    try:
        yield value
    finally:
        correlation_id_var.reset(token)


def _rows(migrator_engine: Engine) -> list[dict[str, Any]]:
    with migrator_engine.connect() as c:
        return [dict(row) for row in c.execute(ROWS).mappings()]


def _diag_message(error: pytest.ExceptionInfo[ProgrammingError]) -> str:
    orig = error.value.orig
    assert isinstance(orig, psycopg.Error)
    return orig.diag.message_primary or ""


def _assert_permission_denied(error: pytest.ExceptionInfo[ProgrammingError]) -> None:
    """A missing grant (G7), not an RLS check, which has the same SQLSTATE."""
    assert sqlstate_of(error.value) == "42501"
    assert "permission denied" in _diag_message(error)


def _assert_rls_violation(error: pytest.ExceptionInfo[ProgrammingError]) -> None:
    """The owner policy's WITH CHECK, not a missing grant."""
    assert sqlstate_of(error.value) == "42501"
    assert "row-level security" in _diag_message(error)


def _write_for(api_uow, owner: UUID, **arguments: Any) -> UUID:
    with api_uow(principal_for_tests(owner)) as u:
        event_id = write_audit(u, **arguments)
        u.commit()
    return event_id


# The writer ----------------------------------------------------------------------


def test_write_audit_records_actor_and_correlation(
    api_uow, migrator_engine, owners, correlation_id
):
    object_id = new_id()
    details = {"reason": "bad_code", "attempt": 6, "throttled": False}
    event_id = _write_for(
        api_uow,
        owners.a,
        action="auth.step_up",
        result="failure",
        object_type="identity.session",
        object_id=object_id,
        details=details,
    )
    [row] = _rows(migrator_engine)
    del row["occurred_at"]
    assert row == {
        "id": event_id,
        "owner_id": owners.a,
        "actor": "owner",
        "action": "auth.step_up",
        "object_type": "identity.session",
        "object_id": object_id,
        "result": "failure",
        "correlation_id": correlation_id,
        "details": details,
    }
    assert row["correlation_id"] == current_correlation_id()


def test_write_audit_defaults(api_uow, migrator_engine, owners, correlation_id):
    _write_for(api_uow, owners.a, action="auth.signout")
    [row] = _rows(migrator_engine)
    assert (row["actor"], row["result"]) == ("owner", "success")
    assert (row["object_type"], row["object_id"]) == (None, None)
    assert row["details"] == {}
    assert row["correlation_id"] == correlation_id


def test_occurred_at_is_set_by_the_database(api_uow, migrator_engine, owners):
    with api_uow(principal_for_tests(owners.a)) as u:
        started = u.session.scalar(text("select now()"))
        write_audit(u, action="auth.signin")
        u.commit()
    [row] = _rows(migrator_engine)
    # now() is the start of the transaction, so only a database default gives it.
    assert started is not None
    assert started.tzinfo is not None
    assert row["occurred_at"] == started


def test_write_audit_returns_a_new_id_each_time(api_uow, migrator_engine, owners):
    with api_uow(principal_for_tests(owners.a)) as u:
        first = write_audit(u, action="auth.signin")
        second = write_audit(u, action="auth.signin")
        u.commit()
    assert first != second
    assert {row["id"] for row in _rows(migrator_engine)} == {first, second}


def test_write_audit_requires_owner(api_engine, migrator_engine):
    # Ruling T12: no owner and no owner_id is a ValueError, raised before any SQL.
    with UnitOfWork(
        api_engine, None, statement_timeout_ms=API_STATEMENT_TIMEOUT_MS
    ) as u:
        with pytest.raises(ValueError, match="owner"):
            write_audit(u, action="cli.maintenance_changed", actor="cli")
        # No statement failed, so the transaction still works and can commit.
        assert u.session.scalar(text("select 1")) == 1
        u.commit()
    assert _rows(migrator_engine) == []


@pytest.mark.parametrize("ending", ["no_commit", "error"])
def test_audit_row_rolls_back_with_its_command(
    api_uow, migrator_engine, owners, ending
):
    def run_command() -> None:
        with api_uow(principal_for_tests(owners.a)) as u:
            write_audit(u, action="auth.signin")
            if ending == "error":
                raise LookupError

    if ending == "error":
        with pytest.raises(LookupError):
            run_command()
    else:
        run_command()
    assert _rows(migrator_engine) == []


def test_cli_writes_for_an_owner_without_a_principal(migrator_engine, owners):
    # The admin CLI connects as the migrator (BYPASSRLS) and names the owner itself.
    with UnitOfWork(
        migrator_engine, None, statement_timeout_ms=CLI_STATEMENT_TIMEOUT_MS
    ) as u:
        write_audit(
            u,
            action="cli.maintenance_changed",
            actor="cli",
            owner_id=owners.a,
            details={"enabled": True},
        )
        u.commit()
    [row] = _rows(migrator_engine)
    assert (row["owner_id"], row["actor"], row["details"]) == (
        owners.a,
        "cli",
        {"enabled": True},
    )


# Owner isolation (SR-02) ---------------------------------------------------------


def test_audit_rows_are_owner_scoped(api_uow, owners):
    _write_for(api_uow, owners.a, action="auth.signin")
    _write_for(api_uow, owners.b, action="auth.signout")
    with api_uow(principal_for_tests(owners.b)) as u:
        assert u.session.execute(OWNERS_AND_ACTIONS).all() == [
            (owners.b, "auth.signout")
        ]
    with api_uow(principal_for_tests(owners.a)) as u:
        assert u.session.execute(OWNERS_AND_ACTIONS).all() == [
            (owners.a, "auth.signin")
        ]
    with api_uow(None) as u:
        assert u.session.execute(OWNERS_AND_ACTIONS).all() == []


def test_owner_id_argument_is_still_bound_by_rls(api_uow, migrator_engine, owners):
    # Without a principal, kanakku_api cannot write a row for any owner it names.
    with api_uow(None) as u, pytest.raises(ProgrammingError) as error:
        write_audit(u, action="cli.sessions_revoked", actor="cli", owner_id=owners.a)
    _assert_rls_violation(error)
    assert _rows(migrator_engine) == []


def test_api_role_cannot_insert_for_another_owner(api_uow, migrator_engine, owners):
    row = {"id": new_id(), "owner": owners.b, "actor": "owner"}
    with (
        api_uow(principal_for_tests(owners.a)) as u,
        pytest.raises(ProgrammingError) as error,
    ):
        u.session.execute(
            RAW_INSERT, {**row, "action": "auth.signin", "result": "success"}
        )
    _assert_rls_violation(error)
    assert _rows(migrator_engine) == []


# Append-only (AUD-02, SR-06) -----------------------------------------------------

REWRITES = {
    "update": "update audit.events set result = 'success'",
    "update_owner": "update audit.events set owner_id = gen_random_uuid()",
    "delete": "delete from audit.events",
    "truncate": "truncate audit.events",
}


@pytest.mark.parametrize("statement", REWRITES.values(), ids=REWRITES.keys())
def test_api_role_cannot_update_or_delete_audit(
    engine_for, api_uow, migrator_engine, owners, statement
):
    _write_for(api_uow, owners.a, action="auth.signin", result="failure")
    with engine_for("kanakku_api").connect() as c:
        c.execute(SET_OWNER, {"owner": str(owners.a)})
        # The row is visible to its owner, so a refusal is the missing grant, not RLS.
        assert c.scalar(text("select count(*) from audit.events")) == 1
        with pytest.raises(ProgrammingError) as error:
            c.execute(text(statement))
    _assert_permission_denied(error)
    [row] = _rows(migrator_engine)
    assert (row["owner_id"], row["result"]) == (owners.a, "failure")


def test_audit_events_grants_only_insert_and_select_to_the_api(migrator_engine):
    with migrator_engine.connect() as c:
        assert {tuple(row) for row in c.execute(GRANTS)} == {
            ("kanakku_api", "INSERT"),
            ("kanakku_api", "SELECT"),
        }
        # No column grant either: a column UPDATE would rewrite an event.
        assert c.scalars(COLUMN_GRANTS).all() == []
        assert c.scalar(TABLE_OWNER) == MIGRATOR


# The table -----------------------------------------------------------------------

BAD_ACTIONS = ["Bad Action", "auth", "auth.", ".auth", "auth.sign-in", "auth.signin\n"]


@pytest.mark.parametrize("action", BAD_ACTIONS)
def test_action_format_is_enforced(api_uow, owners, action):
    with api_uow(principal_for_tests(owners.a)) as u:
        # The writer refuses it before the INSERT, so the transaction stays usable.
        with pytest.raises(ValueError, match="action"):
            write_audit(u, action=action)
        # The table refuses it too, for any writer that skips write_audit.
        row = {"id": new_id(), "owner": owners.a, "actor": "owner", "result": "success"}
        with pytest.raises(IntegrityError) as error:
            u.session.execute(RAW_INSERT, {**row, "action": action})
    assert sqlstate_of(error.value) == "23514"


@pytest.mark.parametrize(
    ("actor", "result"),
    [("user", "success"), ("owner", "ok")],
    ids=["actor", "result"],
)
def test_actor_and_result_are_enforced(api_uow, owners, actor, result):
    row = {"id": new_id(), "owner": owners.a, "action": "auth.signin"}
    with (
        api_uow(principal_for_tests(owners.a)) as u,
        pytest.raises(IntegrityError) as error,
    ):
        u.session.execute(RAW_INSERT, {**row, "actor": actor, "result": result})
    assert sqlstate_of(error.value) == "23514"


def test_audit_events_columns(migrator_engine):
    with migrator_engine.connect() as c:
        columns = c.execute(COLUMNS).all()
    assert [tuple(column) for column in columns] == [
        ("id", "uuid", "NO", None),
        ("owner_id", "uuid", "NO", None),
        ("actor", "text", "NO", None),
        ("action", "text", "NO", None),
        ("object_type", "text", "YES", None),
        ("object_id", "uuid", "YES", None),
        ("result", "text", "NO", None),
        ("correlation_id", "text", "YES", None),
        ("details", "jsonb", "NO", "'{}'::jsonb"),
        ("occurred_at", "timestamp with time zone", "NO", "now()"),
    ]


def test_audit_events_has_owner_time_index(migrator_engine):
    with migrator_engine.connect() as c:
        definitions = c.scalars(INDEXES).all()
    assert any("(owner_id, occurred_at DESC)" in d for d in definitions)


def test_audit_events_is_under_forced_owner_rls(migrator_engine):
    with migrator_engine.connect() as c:
        forced = c.scalar(
            text(
                "select relrowsecurity and relforcerowsecurity"
                " from pg_catalog.pg_class where oid = 'audit.events'::regclass"
            )
        )
        assert forced is True
        assert "audit.events" not in find_tables_without_forced_rls(c)
