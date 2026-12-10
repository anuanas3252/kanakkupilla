"""The unit of work: one transaction per command, with the owner context and a
statement timeout (ARCHITECTURE 6.4 and 7.8, SR-01, AD-10).

A command opens one unit of work, does all its writes through `session`, and calls
`commit()` once. Leaving the `with` block without `commit()`, or with an exception,
rolls everything back.

On entry the unit sets, for its transaction only (`set_config(..., true)`, which is
`SET LOCAL`), the statement timeout and `app.owner_id` from the principal. Both values
are bound parameters. The settings end with the transaction, so a pooled connection
never carries one owner's context into the next unit of work.

A unit without a principal sets `app.owner_id` to `NO_OWNER_ID`, the nil UUID, and so
sees no owned row. It cannot leave the setting unset: once any transaction on a
connection has set `app.owner_id`, PostgreSQL keeps the name defined with the value
`''` after the transaction ends, and the policy cast `''::uuid` raises an error instead
of matching nothing. Owner IDs are UUIDv7, so no owner has the nil UUID.

A unit runs exactly one transaction. It cannot be entered twice, and after `commit()`
neither the unit nor its session runs another statement. Its session does not begin
a transaction on its own and expires nothing on commit, so no attribute access can
start a second transaction outside the owner context.
"""

from collections.abc import Callable
from enum import Enum, auto
from types import TracebackType
from typing import Final, Self
from uuid import UUID

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from kanakku.platform.security.principal import Principal

# The owner context of a unit without a principal. It matches no owner's rows.
NO_OWNER_ID: Final = UUID(int=0)

_SET_STATEMENT_TIMEOUT: Final = text(
    "SELECT set_config('statement_timeout', :ms, true)"
)
_SET_OWNER: Final = text("SELECT set_config('app.owner_id', :owner, true)")


class _State(Enum):
    NEW = auto()
    OPEN = auto()
    ENDING = auto()
    COMMITTED = auto()
    CLOSED = auto()


def _check_statement_timeout(statement_timeout_ms: int) -> None:
    # bool is an int; True would mean 1 ms. Zero would turn the timeout off.
    if isinstance(statement_timeout_ms, bool) or not isinstance(
        statement_timeout_ms, int
    ):
        message = "statement_timeout_ms must be an int"
        raise TypeError(message)
    if statement_timeout_ms <= 0:
        message = "statement_timeout_ms must be positive"
        raise ValueError(message)


class UnitOfWork:
    """One transaction for one command, scoped to `principal`'s owner."""

    __slots__ = ("_engine", "_principal", "_session", "_state", "_statement_timeout_ms")

    def __init__(
        self,
        engine: Engine,
        principal: Principal | None,
        *,
        statement_timeout_ms: int,
    ) -> None:
        _check_statement_timeout(statement_timeout_ms)
        if principal is not None and not isinstance(principal, Principal):
            message = "principal must be a Principal or None"
            raise TypeError(message)
        self._engine = engine
        self._principal = principal
        self._statement_timeout_ms = statement_timeout_ms
        self._session: Session | None = None
        self._state = _State.NEW

    @property
    def principal(self) -> Principal | None:
        return self._principal

    @property
    def session(self) -> Session:
        """The session of the open transaction. It raises once the unit has ended."""
        if self._state is not _State.OPEN or self._session is None:
            message = "the unit of work is not open"
            raise RuntimeError(message)
        return self._session

    def __enter__(self) -> Self:
        if self._state is not _State.NEW:
            message = "a unit of work is entered only once"
            raise RuntimeError(message)
        session = Session(
            self._engine,
            autobegin=False,
            expire_on_commit=False,
            close_resets_only=False,
        )
        try:
            session.begin()
            session.execute(
                _SET_STATEMENT_TIMEOUT, {"ms": str(self._statement_timeout_ms)}
            )
            owner_id = (
                NO_OWNER_ID if self._principal is None else self._principal.owner_id
            )
            session.execute(_SET_OWNER, {"owner": str(owner_id)})
        except BaseException:
            session.close()
            self._state = _State.CLOSED
            raise
        self._session = session
        self._state = _State.OPEN
        return self

    def commit(self) -> None:
        """Commit the transaction. Nothing runs in this unit afterwards."""
        session = self.session
        # If the commit fails, the unit stays closed to new work and exit rolls back.
        self._state = _State.ENDING
        session.commit()
        self._state = _State.COMMITTED

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        session, self._session = self._session, None
        committed = self._state is _State.COMMITTED
        self._state = _State.CLOSED
        if session is None:
            return
        try:
            if not committed:
                session.rollback()
        finally:
            session.close()


UowFactory = Callable[[Principal | None], UnitOfWork]


def make_uow_factory(engine: Engine, *, statement_timeout_ms: int) -> UowFactory:
    """A factory of units of work on `engine`, each with this statement timeout."""
    _check_statement_timeout(statement_timeout_ms)

    def open_unit(principal: Principal | None) -> UnitOfWork:
        return UnitOfWork(engine, principal, statement_timeout_ms=statement_timeout_ms)

    return open_unit
