"""Identity commands: the admin part (Task 16; AD-23, ARCHITECTURE 6.5 and 11.4).

The admin CLI runs these as kanakku_migrator, through a unit of work with no principal.
That role has BYPASSRLS and inserts into `identity.owners`, which the API role cannot,
so every command here decides owner scope itself instead of leaning on RLS.

- `create_owner` makes the single owner (there is no sign-up route). The input is
  checked first, the login and then the password, so a bad value costs no Argon2 time
  and opens no transaction. The owner row, the 10 recovery-code hashes and the audit
  event are one transaction. The TOTP secret is stored sealed, with
  `aad = totp_aad(owner_id)`. The plain password, secret and codes live only in the
  returned `OwnerCreated`; none of them is logged or audited.
- `revoke_all_sessions_admin` revokes every session that is not revoked yet.
- `set_maintenance_admin` turns `ops.maintenance` on or off. The free-text reason goes
  to `ops.maintenance` only; the audit event holds just `{"enabled": bool}`.

Audit events use the actor `cli` and the owner's id. Before the first owner exists there
is nobody to write the event for, so a command then writes none and still succeeds
(ruling T12).
"""

from dataclasses import dataclass
from typing import Final
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from kanakku.kernel.clock import Clock
from kanakku.kernel.errors import Conflict, FieldError, ValidationFailed
from kanakku.kernel.ids import new_id
from kanakku.modules.identity import models
from kanakku.modules.identity.domain.login import normalize_login
from kanakku.modules.identity.domain.passwords import (
    hash_password,
    validate_new_password,
)
from kanakku.modules.identity.domain.recovery import (
    hash_recovery_code,
    new_recovery_codes,
)
from kanakku.modules.identity.domain.totp import new_totp_secret, provisioning_uri
from kanakku.platform.audit import write_audit
from kanakku.platform.db.maintenance import set_maintenance
from kanakku.platform.db.uow import UnitOfWork, UowFactory
from kanakku.platform.security.crypto import Sealer

# The longest maintenance reason. It matches the audit writer's limit on a detail text.
MAX_REASON_LENGTH: Final = 200

_UNIQUE_VIOLATION: Final = "23505"
_OWNER_EXISTS: Final = "owner_exists"
_OWNER_EXISTS_DETAIL: Final = "An owner already exists."


@dataclass(frozen=True, slots=True)
class OwnerCreated:
    """What `create_owner` returns. The CLI shows it once and keeps nothing."""

    owner_id: UUID
    login: str
    totp_secret: str
    provisioning_uri: str
    recovery_codes: list[str]


def totp_aad(owner_id: UUID) -> bytes:
    """The AAD that binds an owner's sealed TOTP secret to that owner."""
    return owner_id.bytes + b"/totp"


def _owner_exists(unit: UnitOfWork) -> bool:
    return unit.session.execute(select(models.owners.c.id).limit(1)).first() is not None


def _single_owner_id(unit: UnitOfWork) -> UUID | None:
    """The owner's id, or None before the first owner exists.

    More than one owner breaks the `owners_single_owner` index and raises
    `MultipleResultsFound`, which is louder than guessing.
    """
    return unit.session.execute(select(models.owners.c.id)).scalar_one_or_none()


def _audit_as_cli(
    unit: UnitOfWork, action: str, details: dict[str, str | int | bool]
) -> None:
    owner_id = _single_owner_id(unit)
    if owner_id is None:
        return
    write_audit(unit, action=action, actor="cli", owner_id=owner_id, details=details)


def _is_unique_violation(error: IntegrityError) -> bool:
    return getattr(error.orig, "sqlstate", None) == _UNIQUE_VIOLATION


def create_owner(
    uow: UowFactory, sealer: Sealer, clock: Clock, *, login: str, password: str
) -> OwnerCreated:
    """Create the single owner. Raise `Conflict(code="owner_exists")` if one exists.

    Raise `ValidationFailed` for a login or password that breaks the rules. The check
    for an existing owner comes first; the unique index `owners_single_owner` stops a
    second owner that slips past it, and the same error is raised for that.
    """
    normalized = normalize_login(login)
    validate_new_password(password, field="password")

    owner_id = new_id()
    totp_secret = new_totp_secret()
    codes = new_recovery_codes()
    # Hash before the transaction opens: Argon2 takes a while.
    password_hash = hash_password(password)
    code_hashes = [hash_recovery_code(code) for code in codes]
    sealed_secret = sealer.seal(totp_secret.encode("ascii"), aad=totp_aad(owner_id))

    with uow(None) as unit:
        if _owner_exists(unit):
            raise Conflict(_OWNER_EXISTS_DETAIL, code=_OWNER_EXISTS)
        now = clock.now()
        try:
            unit.session.execute(
                insert(models.owners).values(
                    id=owner_id,
                    login=normalized,
                    password_hash=password_hash,
                    totp_secret_ct=sealed_secret,
                    created_at=now,
                )
            )
        except IntegrityError as error:
            if _is_unique_violation(error):
                raise Conflict(_OWNER_EXISTS_DETAIL, code=_OWNER_EXISTS) from None
            raise
        unit.session.execute(
            insert(models.recovery_codes),
            [
                {
                    "id": new_id(),
                    "owner_id": owner_id,
                    "code_hash": code_hash,
                    "created_at": now,
                }
                for code_hash in code_hashes
            ],
        )
        write_audit(
            unit,
            action="cli.owner_created",
            actor="cli",
            owner_id=owner_id,
            object_type="identity.owner",
            object_id=owner_id,
        )
        unit.commit()

    return OwnerCreated(
        owner_id=owner_id,
        login=normalized,
        totp_secret=totp_secret,
        provisioning_uri=provisioning_uri(totp_secret, normalized),
        recovery_codes=codes,
    )


def revoke_all_sessions_admin(uow: UowFactory, clock: Clock) -> int:
    """Revoke every session that is not revoked yet and return how many were.

    A session revoked earlier keeps the time it was revoked.
    """
    with uow(None) as unit:
        revoked = unit.session.execute(
            update(models.sessions)
            .where(models.sessions.c.revoked_at.is_(None))
            .values(revoked_at=clock.now())
            .returning(models.sessions.c.id)
        ).all()
        _audit_as_cli(unit, "cli.sessions_revoked", {"revoked": len(revoked)})
        unit.commit()
    return len(revoked)


def _clean_reason(reason: str | None) -> str | None:
    """The reason as stored: trimmed, or None if blank. One short printable line."""
    if reason is None:
        return None
    cleaned = reason.strip()
    if not cleaned:
        return None
    if len(cleaned) > MAX_REASON_LENGTH or not cleaned.isprintable():
        raise ValidationFailed(
            errors=[
                FieldError(
                    ("reason",),
                    "invalid_reason",
                    f"Use one line of at most {MAX_REASON_LENGTH} characters.",
                )
            ]
        )
    return cleaned


def set_maintenance_admin(
    uow: UowFactory, *, enabled: bool, reason: str | None = None
) -> None:
    """Turn maintenance mode on or off. Turning it off clears the reason.

    The reason is free text, so it goes to `ops.maintenance` only. The audit event
    holds `{"enabled": bool}` and nothing the operator typed.
    """
    stored_reason = _clean_reason(reason) if enabled else None
    with uow(None) as unit:
        set_maintenance(
            unit.session.connection(), enabled=enabled, reason=stored_reason
        )
        _audit_as_cli(unit, "cli.maintenance_changed", {"enabled": enabled})
        unit.commit()
