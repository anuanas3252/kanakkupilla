"""The unit of work: one transaction per command, scoped to the principal's owner, with
a statement timeout (SR-01, ARCHITECTURE 6.4 and 7.8).

The probe table `ops.rls_probe` is created as the migrator with
`owner_rls_statements("ops.rls_probe")`, the one source of the owner policy SQL, and
`GRANT SELECT, INSERT TO kanakku_api`, then seeded with one row for owner A and one for
owner B. Every runtime path runs as kanakku_api.

A unit without a principal sets `app.owner_id` to '', never to a stand-in owner. The
policy reads '' as NULL (ruling R-RLS), so the unit sees no row and cannot insert one,
also on a pooled connection that served an owner before.
"""

from collections.abc import Iterator
from typing import NamedTuple
from uuid import UUID

import pytest
from sqlalchemy import Engine, event, text
from sqlalchemy.exc import InvalidRequestError, OperationalError, ProgrammingError
from sqlalchemy.orm import Session

from kanakku.kernel.ids import new_id
from kanakku.platform.db.engine import create_db_engine
from kanakku.platform.db.migration_helpers import owner_rls_statements
from kanakku.platform.db.uow import UnitOfWork, make_uow_factory
from tests.factories.principals import principal_for_tests
from tests.integration.harness import role_url, sqlstate_of

API = "kanakku_api"
API_TIMEOUT_MS = 5000
INSERT = text("insert into ops.rls_probe (owner_id, label) values (:owner, :label)")
LABELS = text("select label from ops.rls_probe order by label")
OWNER_SETTING = text("select current_setting('app.owner_id', true)")
TIMEOUT_SETTING = text("select current_setting('statement_timeout')")
BACKEND_PID = text("select pg_backend_pid()")


class Owners(NamedTuple):
    a: UUID
    b: UUID


@pytest.fixture
def owners(migrator_engine: Engine) -> Iterator[Owners]:
    """Create and seed the probe table as the migrator; drop it afterwards."""
    seeded = Owners(a=new_id(), b=new_id())
    with migrator_engine.begin() as c:
        c.execute(text("drop table if exists ops.rls_probe"))
        c.execute(text("create table ops.rls_probe (owner_id uuid, label text)"))
        for statement in owner_rls_statements("ops.rls_probe"):
            c.execute(text(statement))
        c.execute(text("grant select, insert on ops.rls_probe to kanakku_api"))
        c.execute(INSERT, [{"owner": seeded.a, "label": "a"}])
        c.execute(INSERT, [{"owner": seeded.b, "label": "b"}])
    try:
        yield seeded
    finally:
        with migrator_engine.begin() as c:
            c.execute(text("drop table ops.rls_probe"))


@pytest.fixture
def one_connection_engine(worker_db: str) -> Iterator[Engine]:
    """A kanakku_api engine that reuses one pooled connection for sequential work."""
    engine = create_db_engine(
        role_url(API, worker_db), pool_size=1, application_name="kanakku-uow-probe"
    )
    try:
        yield engine
    finally:
        engine.dispose()


def _labels(session: Session) -> list[str]:
    return list(session.scalars(LABELS))


def _stored_labels(migrator_engine: Engine) -> list[str]:
    with migrator_engine.connect() as c:
        return list(c.scalars(LABELS))


def test_uow_sees_only_its_owner_rows(api_uow, owners):
    with api_uow(principal_for_tests(owners.a)) as u:
        assert _labels(u.session) == ["a"]
    with api_uow(principal_for_tests(owners.b)) as u:
        assert _labels(u.session) == ["b"]


def test_uow_without_principal_sees_nothing(api_uow, owners):
    with api_uow(None) as u:
        assert _labels(u.session) == []


def test_uow_cannot_insert_for_another_owner(api_uow, owners, migrator_engine):
    with api_uow(principal_for_tests(owners.a)) as u:
        with pytest.raises(ProgrammingError) as error:
            u.session.execute(INSERT, {"owner": owners.b, "label": "b2"})
        assert sqlstate_of(error.value) == "42501"
    assert _stored_labels(migrator_engine) == ["a", "b"]


def test_uow_without_principal_cannot_insert(api_uow, owners, migrator_engine):
    with api_uow(None) as u:
        with pytest.raises(ProgrammingError) as error:
            u.session.execute(INSERT, {"owner": owners.a, "label": "a2"})
        assert sqlstate_of(error.value) == "42501"
    assert _stored_labels(migrator_engine) == ["a", "b"]


def test_uow_commit_keeps_its_owner_rows(api_uow, owners, migrator_engine):
    with api_uow(principal_for_tests(owners.a)) as u:
        u.session.execute(INSERT, {"owner": owners.a, "label": "a2"})
        u.commit()
    assert _stored_labels(migrator_engine) == ["a", "a2", "b"]


def test_uow_rolls_back_without_commit(api_uow, owners, migrator_engine):
    with api_uow(principal_for_tests(owners.a)) as u:
        u.session.execute(INSERT, {"owner": owners.a, "label": "a2"})
        assert _labels(u.session) == ["a", "a2"]
    assert _stored_labels(migrator_engine) == ["a", "b"]


def test_uow_rolls_back_on_error(api_uow, owners, migrator_engine):
    def write_then_fail() -> None:
        with api_uow(principal_for_tests(owners.a)) as u:
            u.session.execute(INSERT, {"owner": owners.a, "label": "a2"})
            raise LookupError

    with pytest.raises(LookupError):
        write_then_fail()
    assert _stored_labels(migrator_engine) == ["a", "b"]


def test_uow_statement_timeout_cancels(api_engine):
    with make_uow_factory(api_engine, statement_timeout_ms=100)(None) as u:
        assert u.session.scalar(TIMEOUT_SETTING) == "100ms"
        with pytest.raises(OperationalError) as error:
            u.session.execute(text("select pg_sleep(0.3)"))
        assert sqlstate_of(error.value) == "57014"


def test_api_uow_uses_the_api_statement_timeout(api_uow):
    with api_uow(None) as u:
        assert u.session.scalar(TIMEOUT_SETTING) == "5s"


@pytest.mark.parametrize("with_principal", [True, False], ids=["principal", "none"])
def test_uow_sets_its_context_with_bound_parameters(api_engine, with_principal):
    owner_id = new_id()
    principal = principal_for_tests(owner_id) if with_principal else None
    # Without a principal the owner is empty, never a stand-in owner (ruling R-RLS).
    owner = str(owner_id) if with_principal else ""
    calls: list[tuple[str, object]] = []

    def record(_conn, _cursor, statement, parameters, _context, _many):
        if "set_config" in statement:
            calls.append((statement, parameters))

    event.listen(api_engine, "before_cursor_execute", record)
    try:
        with make_uow_factory(api_engine, statement_timeout_ms=1234)(principal) as u:
            assert u.session.scalar(OWNER_SETTING) == owner
    finally:
        event.remove(api_engine, "before_cursor_execute", record)
    assert [parameters for _, parameters in calls] == [
        {"ms": "1234"},
        {"owner": owner},
    ]
    assert ["statement_timeout" in statement for statement, _ in calls] == [True, False]
    assert all(str(owner_id) not in statement for statement, _ in calls)


@pytest.mark.parametrize("ending", ["commit", "rollback", "error"])
def test_owner_context_ends_with_the_unit_of_work(
    one_connection_engine, owners, ending
):
    uow = make_uow_factory(one_connection_engine, statement_timeout_ms=1234)
    pids: list[int] = []

    def run_unit() -> None:
        with uow(principal_for_tests(owners.a)) as u:
            pids.append(u.session.scalar(BACKEND_PID))
            assert u.session.scalar(OWNER_SETTING) == str(owners.a)
            assert u.session.scalar(TIMEOUT_SETTING) == "1234ms"
            if ending == "commit":
                u.commit()
            elif ending == "error":
                raise LookupError

    if ending == "error":
        with pytest.raises(LookupError):
            run_unit()
    else:
        run_unit()
    [pid] = pids

    # The same pooled connection carries neither the owner nor the timeout of the unit.
    with one_connection_engine.connect() as c:
        assert c.scalar(BACKEND_PID) == pid
        assert c.scalar(OWNER_SETTING) in {None, ""}
        assert c.scalar(TIMEOUT_SETTING) == "5s"

    # A later unit of work without a principal on that connection still sees nothing.
    with uow(None) as u:
        assert u.session.scalar(BACKEND_PID) == pid
        assert _labels(u.session) == []


def test_reused_connection_without_principal_reads_nothing_and_cannot_insert(
    one_connection_engine, owners, migrator_engine
):
    uow = make_uow_factory(one_connection_engine, statement_timeout_ms=API_TIMEOUT_MS)
    with uow(principal_for_tests(owners.a)) as u:
        pid = u.session.scalar(BACKEND_PID)
        u.session.execute(INSERT, {"owner": owners.a, "label": "a2"})
        u.commit()

    # The connection now holds app.owner_id as '' at session level. A unit without a
    # principal on it reads no row and raises nothing.
    with uow(None) as u:
        assert u.session.scalar(BACKEND_PID) == pid
        assert u.session.scalar(OWNER_SETTING) == ""
        assert _labels(u.session) == []

    # Nor can it insert, for any owner: the RLS check rejects the row (G7).
    for owner in (owners.a, owners.b):
        with uow(None) as u:
            assert u.session.scalar(BACKEND_PID) == pid
            with pytest.raises(ProgrammingError) as error:
                u.session.execute(INSERT, {"owner": owner, "label": "x"})
            assert sqlstate_of(error.value) == "42501"
    assert _stored_labels(migrator_engine) == ["a", "a2", "b"]


def test_uow_runs_exactly_one_transaction(api_uow, owners, migrator_engine):
    uow = api_uow(principal_for_tests(owners.a))
    with pytest.raises(RuntimeError):
        _ = uow.session
    with uow as u:
        session = u.session
        session.execute(INSERT, {"owner": owners.a, "label": "a2"})
        u.commit()
        # Nothing after the commit runs, through the unit or through the session.
        with pytest.raises(RuntimeError):
            _ = u.session
        with pytest.raises(RuntimeError):
            u.commit()
        with pytest.raises(InvalidRequestError):
            session.execute(INSERT, {"owner": owners.a, "label": "a3"})
    with pytest.raises(InvalidRequestError):
        session.execute(INSERT, {"owner": owners.a, "label": "a4"})
    with pytest.raises(RuntimeError), uow:
        pass
    assert _stored_labels(migrator_engine) == ["a", "a2", "b"]


def test_uow_exposes_its_principal_read_only(api_uow):
    principal = principal_for_tests(new_id())
    uow = api_uow(principal)
    assert uow.principal is principal
    assert api_uow(None).principal is None
    with pytest.raises(AttributeError):
        uow.principal = None


@pytest.mark.parametrize(
    ("timeout", "error"),
    [
        (0, ValueError),
        (-1, ValueError),
        (True, TypeError),
        (1.5, TypeError),
        ("100", TypeError),
    ],
)
def test_uow_rejects_a_bad_statement_timeout(api_engine, timeout, error):
    with pytest.raises(error):
        UnitOfWork(api_engine, None, statement_timeout_ms=timeout)
    with pytest.raises(error):
        make_uow_factory(api_engine, statement_timeout_ms=timeout)


FIXED_OWNER = UUID("01890a5d-ac96-774b-bcce-b302099a8057")


@pytest.mark.parametrize(
    "principal",
    [FIXED_OWNER, str(FIXED_OWNER), object()],
    ids=["uuid", "str", "object"],
)
def test_uow_rejects_anything_but_a_principal(api_engine, principal):
    with pytest.raises(TypeError):
        UnitOfWork(api_engine, principal, statement_timeout_ms=API_TIMEOUT_MS)
