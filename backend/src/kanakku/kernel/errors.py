"""Typed errors (AD-18).

Domain code raises these. Only `platform/web` turns them into RFC 9457 problem
details, and it maps each type to an HTTP status. A new subclass needs a status there.

Never put money values, payees, document text, prompts, or tokens in `detail` or in
a `FieldError` message. Both reach the client and may reach the logs.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, ClassVar


@dataclass(frozen=True, slots=True)
class FieldError:
    """One problem with one input field.

    `loc` is the path to the field, such as `("body", "login")`.
    """

    loc: tuple[str | int, ...]
    code: str
    message: str


class KanakkuError(Exception):
    """Base of every typed error. Raise a subclass, not this class."""

    default_code: ClassVar[str] = "unexpected"

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: str | None = None,
        errors: Sequence[FieldError] = (),
        retry_after: int | None = None,
    ) -> None:
        self.code: str = code if code is not None else self.default_code
        self.detail: str | None = detail
        self.errors: tuple[FieldError, ...] = tuple(errors)
        self.retry_after: int | None = retry_after
        super().__init__(detail if detail is not None else self.code)

    def __reduce__(self) -> tuple[Any, ...]:
        # The default reduce calls `cls(*args)`, which drops the keyword-only arguments.
        return (
            _rebuild,
            (type(self), self.detail, self.code, self.errors, self.retry_after),
        )


def _rebuild(
    error_type: type[KanakkuError],
    detail: str | None,
    code: str,
    errors: tuple[FieldError, ...],
    retry_after: int | None,
) -> KanakkuError:
    return error_type(detail, code=code, errors=errors, retry_after=retry_after)


class ValidationFailed(KanakkuError):
    default_code = "validation_failed"


class IdempotencyKeyReused(KanakkuError):
    default_code = "idempotency_key_reused"


class Unauthenticated(KanakkuError):
    default_code = "unauthenticated"


class StepUpRequired(KanakkuError):
    default_code = "step_up_required"


class Forbidden(KanakkuError):
    default_code = "forbidden"


class NotFound(KanakkuError):
    default_code = "not_found"


class Conflict(KanakkuError):
    default_code = "conflict"


class PreconditionRequired(KanakkuError):
    default_code = "precondition_required"


class RateLimited(KanakkuError):
    """The caller must wait. `retry_after` is in seconds and is required."""

    default_code = "rate_limited"

    def __init__(
        self,
        detail: str | None = None,
        *,
        code: str | None = None,
        errors: Sequence[FieldError] = (),
        retry_after: int | None = None,
    ) -> None:
        if retry_after is None:
            message = "RateLimited requires retry_after"
            raise ValueError(message)
        super().__init__(detail, code=code, errors=errors, retry_after=retry_after)


class Unavailable(KanakkuError):
    default_code = "unavailable"


class Unexpected(KanakkuError):
    default_code = "unexpected"
