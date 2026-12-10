"""The audit writer (AUD-01, AUD-02, ARCHITECTURE 6.4 and 11.4).

A command writes its audit event with `write_audit`, through its own unit of work, so
the event commits or rolls back with the change it records (AD-10, one transaction per
command). Events go to `audit.events`. Runtime roles may insert and read them, never
update or delete them (SR-06), and the owner policy binds every row to the owner in
`app.owner_id` (SR-02).

The owner of an event is the principal's owner. `owner_id` serves a unit of work
without a principal: the admin CLI, which connects as kanakku_migrator. That role
bypasses RLS, so the writer checks the owner itself:

- With neither a principal nor `owner_id`, it raises `ValueError`. A caller that can
  run before any owner exists writes no event then (ruling T12).
- An `owner_id` that differs from the principal's owner raises `ValueError`.
- The `owner` actor needs a principal. The CLI writes as `cli`, a job as `system`.

Under a runtime role the policy's WITH CHECK still binds `owner_id` to `app.owner_id`,
so a unit without a principal cannot write an event for any owner.

Every argument is checked before the INSERT. A bad call raises `ValueError` or
`TypeError`, sends nothing to the database, and leaves the transaction usable. The
action follows the table's CHECK. The details are flat labels, never a secret, token,
password or money value (SECURITY 3, SR-20): each key is snake_case and names none of
those, and each value is an int, a bool, or one short printable line of text. A float
or a Decimal is refused. The correlation ID comes from the context
(`current_correlation_id`), never from the caller, and the database sets `occurred_at`.
Bound parameters carry every value (SR-07). The writer logs nothing.
"""

import json
import re
from collections.abc import Mapping
from typing import Final, Literal, get_args
from uuid import UUID

from sqlalchemy import text

from kanakku.kernel.ids import new_id
from kanakku.platform.db.uow import UnitOfWork
from kanakku.platform.telemetry.correlation import current_correlation_id

AuditResult = Literal["success", "failure", "denied"]
AuditActor = Literal["owner", "system", "cli"]
AuditDetail = Mapping[str, str | int | bool]

# The longest text a detail value may hold. Details are labels such as a reason or a
# method, not free text, so document text or a prompt cannot fit.
MAX_DETAIL_TEXT: Final = 200

_RESULTS: Final[frozenset[str]] = frozenset(get_args(AuditResult))
_ACTORS: Final[frozenset[str]] = frozenset(get_args(AuditActor))

# The table's CHECK, `^[a-z_]+(\.[a-z_]+)+$`, as fullmatch: `$` in Python would also
# match before a final newline.
_ACTION: Final = re.compile(r"[a-z_]+(?:\.[a-z_]+)+")
_OBJECT_TYPE: Final = re.compile(r"[a-z_]+(?:\.[a-z_]+)*")
_DETAIL_KEY: Final = re.compile(r"[a-z][a-z0-9_]{0,63}")

# A detail key that contains one of these names a secret, a credential, money, a payee,
# a prompt or a transcript, none of which an audit event may hold.
_FORBIDDEN_KEY_PARTS: Final[tuple[str, ...]] = (
    "password",
    "passphrase",
    "secret",
    "token",
    "cookie",
    "credential",
    "otp_code",
    "recovery_code",
    "private_key",
    "api_key",
    "amount",
    "balance",
    "payee",
    "prompt",
    "transcript",
)

_INSERT: Final = text(
    """
    INSERT INTO audit.events (
      id, owner_id, actor, action, object_type, object_id, result, correlation_id,
      details
    )
    VALUES (
      :id, :owner_id, :actor, :action, :object_type, :object_id, :result,
      :correlation_id, CAST(:details AS jsonb)
    )
    """
)


def _owner_of(uow: UnitOfWork, owner_id: UUID | None, actor: str) -> UUID:
    if owner_id is not None and not isinstance(owner_id, UUID):
        message = "owner_id must be a UUID or None"
        raise TypeError(message)
    principal = uow.principal
    if principal is None:
        if owner_id is None:
            message = "an audit event needs an owner: a principal or owner_id"
            raise ValueError(message)
        if actor == "owner":
            message = "the owner actor needs a principal; use cli or system"
            raise ValueError(message)
        return owner_id
    if owner_id is not None and owner_id != principal.owner_id:
        message = "owner_id must be the principal's owner"
        raise ValueError(message)
    return principal.owner_id


def _check_name(value: object, pattern: re.Pattern[str], field: str) -> None:
    if not isinstance(value, str):
        message = f"{field} must be a str"
        raise TypeError(message)
    if pattern.fullmatch(value) is None:
        message = f"{field} must be lowercase names joined by dots"
        raise ValueError(message)


def _check_detail_key(key: object) -> str:
    if not isinstance(key, str):
        message = "a detail key must be a str"
        raise TypeError(message)
    if _DETAIL_KEY.fullmatch(key) is None:
        message = "a detail key must be snake_case, at most 64 characters"
        raise ValueError(message)
    if any(part in key for part in _FORBIDDEN_KEY_PARTS):
        message = "a detail key must not name a secret, a credential or money"
        raise ValueError(message)
    return key


def _check_detail_value(value: object) -> str | int | bool:
    # bool is an int. A float or a Decimal could be money, so neither is accepted.
    if isinstance(value, int):
        return value
    if not isinstance(value, str):
        message = "a detail value must be a str, an int or a bool"
        raise TypeError(message)
    if len(value) > MAX_DETAIL_TEXT:
        message = f"a detail text must be at most {MAX_DETAIL_TEXT} characters"
        raise ValueError(message)
    # Also refuses lone surrogates and NUL, which jsonb cannot store.
    if not value.isprintable():
        message = "a detail text must be one line of printable characters"
        raise ValueError(message)
    return value


def _details_json(details: AuditDetail | None) -> str:
    if details is None:
        return "{}"
    if not isinstance(details, Mapping):
        message = "details must be a mapping"
        raise TypeError(message)
    # Check and serialise one copy, so a mapping that changes cannot slip past.
    checked = {
        _check_detail_key(key): _check_detail_value(value)
        for key, value in dict(details).items()
    }
    return json.dumps(checked, sort_keys=True)


def write_audit(  # noqa: PLR0913 - the interface fixed by the M0 plan, all keyword-only
    uow: UnitOfWork,
    *,
    action: str,
    result: AuditResult = "success",
    object_type: str | None = None,
    object_id: UUID | None = None,
    details: AuditDetail | None = None,
    actor: AuditActor = "owner",
    owner_id: UUID | None = None,
) -> UUID:
    """Write one audit event in `uow`'s transaction and return its ID.

    The event commits only when the caller commits `uow`. See the module docstring for
    the owner rules and the checks on each argument.
    """
    if not isinstance(uow, UnitOfWork):
        message = "uow must be a UnitOfWork"
        raise TypeError(message)
    if actor not in _ACTORS:
        message = "unknown audit actor"
        raise ValueError(message)
    owner = _owner_of(uow, owner_id, actor)
    _check_name(action, _ACTION, "action")
    if result not in _RESULTS:
        message = "unknown audit result"
        raise ValueError(message)
    if object_type is not None:
        _check_name(object_type, _OBJECT_TYPE, "object_type")
    if object_id is not None and not isinstance(object_id, UUID):
        message = "object_id must be a UUID or None"
        raise TypeError(message)
    details_json = _details_json(details)

    session = uow.session
    event_id = new_id()
    session.execute(
        _INSERT,
        {
            "id": event_id,
            "owner_id": owner,
            "actor": actor,
            "action": action,
            "object_type": object_type,
            "object_id": object_id,
            "result": result,
            "correlation_id": current_correlation_id(),
            "details": details_json,
        },
    )
    return event_id
