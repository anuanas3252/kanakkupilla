"""The principal: who a unit of work acts for (SR-01, ARCHITECTURE 7.8).

The owner context of every database transaction comes only from a `Principal`. Only
two code paths may build one: session validation, through `Principal._from_session`
(in `platform/security/session.py`), and workers, through `Principal.for_job` (M2).
Nothing builds one from a request body, a path, a query string, a prompt, or a tool
argument (PRV-04).

The constructor needs a sentinel that only this module holds, so `Principal(...)`
fails anywhere else. `tests/architecture/test_principal_minting.py` checks that no other
module calls `_from_session` or touches the sentinel. Tests use
`tests/factories/principals.py`.

A principal is immutable, cannot be subclassed, and cannot be pickled, so it never
travels in a job payload or a cache. Its repr leaves out the owner and session IDs.
"""

from typing import Final, Literal, NoReturn, Self, final
from uuid import UUID

type PrincipalKind = Literal["session", "job"]

_MINT: Final = object()
_KINDS: Final[frozenset[str]] = frozenset({"session", "job"})


@final
class Principal:
    """The owner a request or a job acts for. Build one only through `_from_session`."""

    __slots__ = ("kind", "owner_id", "session_id")

    owner_id: UUID
    session_id: UUID | None
    kind: PrincipalKind

    def __init__(
        self,
        *,
        owner_id: UUID,
        session_id: UUID | None,
        kind: PrincipalKind,
        _mint: object,
    ) -> None:
        if _mint is not _MINT:
            message = "a Principal is built only by session validation or a job"
            raise TypeError(message)
        if not isinstance(owner_id, UUID):
            message = "owner_id must be a UUID"
            raise TypeError(message)
        if session_id is not None and not isinstance(session_id, UUID):
            message = "session_id must be a UUID or None"
            raise TypeError(message)
        if kind not in _KINDS:
            message = "unknown principal kind"
            raise ValueError(message)
        object.__setattr__(self, "owner_id", owner_id)
        object.__setattr__(self, "session_id", session_id)
        object.__setattr__(self, "kind", kind)

    @classmethod
    def _from_session(cls, *, owner_id: UUID, session_id: UUID) -> Principal:
        """The principal of a validated session. Only session validation calls this."""
        if not isinstance(session_id, UUID):
            message = "session_id must be a UUID"
            raise TypeError(message)
        return cls(
            owner_id=owner_id, session_id=session_id, kind="session", _mint=_MINT
        )

    def __init_subclass__(cls, **kwargs: object) -> NoReturn:
        message = "Principal cannot be subclassed"
        raise TypeError(message)

    def __setattr__(self, name: str, value: object) -> NoReturn:
        message = "Principal is immutable"
        raise AttributeError(message)

    def __delattr__(self, name: str) -> NoReturn:
        message = "Principal is immutable"
        raise AttributeError(message)

    def __reduce__(self) -> NoReturn:
        # Pickling would let a principal be rebuilt from bytes outside the two paths.
        message = "a Principal cannot be pickled"
        raise TypeError(message)

    def __copy__(self) -> Self:
        return self

    def __deepcopy__(self, memo: dict[int, object]) -> Self:
        return self

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Principal):
            return NotImplemented
        return (self.owner_id, self.session_id, self.kind) == (
            other.owner_id,
            other.session_id,
            other.kind,
        )

    def __hash__(self) -> int:
        return hash((self.owner_id, self.session_id, self.kind))

    def __repr__(self) -> str:
        # The IDs stay out of reprs, so they cannot reach a log line or a traceback.
        return f"Principal(kind={self.kind!r})"
