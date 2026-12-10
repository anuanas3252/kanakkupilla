"""Identity commands: sign-in (Task 18) and the admin part (Task 16).

Sign-in
-------
`sign_in` runs as kanakku_api before any principal exists, so every database step goes
through the SECURITY DEFINER functions of migration 0003, in units of work with no
principal. The steps:

1. A password longer than 1,024 characters after NFKC gets 422 `too_long`, before any
   Argon2 work and without counting as a failure.
2. The throttle (AD-17, SEC-07): the failures of the last 15 minutes, whatever login
   was typed, give the wait. A refused attempt is audited (`throttled`), not counted,
   and gets 429 with `Retry-After`. Otherwise the same transaction looks up the owner
   of the folded login; a login that breaks the login pattern names nobody and is not
   looked up.
3. The password is verified outside any transaction. An unknown login is verified
   against `DUMMY_HASH`, so it costs the same Argon2 time as a wrong password.
4. The second factor. A TOTP code must prove a step after the last one used. A
   recovery code is matched with constant work (`match_recovery_code`): when the
   password was wrong it is still verified, against dummy hashes, so the time does not
   show whether the password matched. Its hashes are read only after the password did.
5. `identity.open_session` uses up the step or burns the code, revokes the owner's
   other sessions after a recovery code (ACC-02), opens the session, and records the
   success, in one statement. It refuses a step or a code that a concurrent sign-in
   used first (KP001, KP002).

Every refusal in steps 3 to 5 records the failure in a transaction of its own (a log
row that the throttle counts and one audit row) and then raises the one error
`Sign-in failed.`. The session token goes back to the router for the cookie only;
the database gets its SHA-256 and the client body its CSRF token. Nothing here logs.

Admin commands
--------------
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

from dataclasses import dataclass, field
from datetime import datetime
from typing import Final
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError

from kanakku.kernel.clock import Clock
from kanakku.kernel.errors import Conflict, FieldError, ValidationFailed
from kanakku.kernel.ids import new_id
from kanakku.modules.identity import models, repository
from kanakku.modules.identity.deps import IdentityDeps
from kanakku.modules.identity.domain.login import (
    fold_login,
    is_valid_login,
    login_fingerprint,
    normalize_login,
)
from kanakku.modules.identity.domain.passwords import (
    DUMMY_HASH,
    hash_password,
    validate_new_password,
    validate_password_length,
    verify_password,
)
from kanakku.modules.identity.domain.recovery import (
    hash_recovery_code,
    match_recovery_code,
    new_recovery_codes,
)
from kanakku.modules.identity.domain.sessions import classify_user_agent
from kanakku.modules.identity.domain.throttle import (
    THROTTLE_WINDOW,
    retry_after_seconds,
)
from kanakku.modules.identity.domain.totp import (
    match_totp_step,
    new_totp_secret,
    provisioning_uri,
    totp_aad,
)
from kanakku.modules.identity.errors import (
    SignInRefused,
    sign_in_failed,
    too_many_attempts,
)
from kanakku.modules.identity.public.schemas import SessionView, SignInRequest
from kanakku.modules.identity.repository import (
    FailureReason,
    OwnerCredentials,
    SessionOpening,
    SignInFailure,
)
from kanakku.platform.audit import write_audit
from kanakku.platform.db.maintenance import set_maintenance
from kanakku.platform.db.uow import UnitOfWork, UowFactory
from kanakku.platform.security.crypto import Sealer
from kanakku.platform.security.csrf import csrf_token_for
from kanakku.platform.security.session import hash_session_token, new_session_token
from kanakku.platform.telemetry.correlation import current_correlation_id

# The longest maintenance reason. It matches the audit writer's limit on a detail text.
MAX_REASON_LENGTH: Final = 200

_UNIQUE_VIOLATION: Final = "23505"
_OWNER_EXISTS: Final = "owner_exists"
_OWNER_EXISTS_DETAIL: Final = "An owner already exists."


# --- Sign-in --------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SignInOutcome:
    """A new session: the token for the cookie, and the view for the response body."""

    session_token: str = field(repr=False)
    view: SessionView


@dataclass(frozen=True, slots=True)
class _SecondFactor:
    """What the second factor proved: a TOTP step or a recovery code, never both."""

    totp_step: int | None = None
    recovery_code_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class _Attempt:
    """One sign-in attempt: its time, its login fingerprint, and its correlation ID."""

    deps: IdentityDeps
    at: datetime
    login_hash: bytes = field(repr=False)
    correlation_id: str

    def record_failure(self, reason: FailureReason) -> None:
        """Write the failure in a transaction of its own, so it stays when we raise."""
        failure = SignInFailure(
            attempt_id=new_id(),
            login_hash=self.login_hash,
            reason=reason,
            at=self.at,
            audit_id=new_id(),
            correlation_id=self.correlation_id,
        )
        with self.deps.uow(None) as unit:
            repository.record_signin_failure(unit, failure)
            unit.commit()


def _second_factor(
    deps: IdentityDeps,
    owner: OwnerCredentials | None,
    req: SignInRequest,
    now: datetime,
) -> _SecondFactor | None:
    """Check the code against `owner`, who is None when the password did not match.

    A recovery code costs the same Argon2 work either way; its hashes are read only for
    an owner whose password matched. A TOTP code is checked only for such an owner.
    """
    if req.recovery_code is not None:
        candidates: list[tuple[UUID, str]] = []
        if owner is not None:
            with deps.uow(None) as unit:
                candidates = list(
                    repository.signin_recovery_codes(unit, owner.owner_id)
                )
        code_id = match_recovery_code(candidates, req.recovery_code)
        return None if code_id is None else _SecondFactor(recovery_code_id=code_id)
    if owner is None or req.totp_code is None:
        return None
    secret = deps.sealer.open(owner.totp_secret_ct, aad=totp_aad(owner.owner_id))
    step = match_totp_step(
        secret.decode("ascii"),
        req.totp_code,
        now=now,
        last_used_step=owner.totp_last_step,
    )
    return None if step is None else _SecondFactor(totp_step=step)


def sign_in(
    deps: IdentityDeps, req: SignInRequest, *, user_agent: str | None
) -> SignInOutcome:
    """Check the credentials and open a session (see the module docstring).

    Raise `ValidationFailed` (`too_long`) for an oversized password, `RateLimited` for
    a throttled attempt, and `Unauthenticated("Sign-in failed.")` for every credential
    or code failure, after recording it.
    """
    validate_password_length(req.password, field="password")
    login = fold_login(req.login)
    attempt = _Attempt(
        deps=deps,
        at=deps.clock.now(),
        login_hash=login_fingerprint(login, deps.fingerprint_key),
        correlation_id=current_correlation_id(),
    )

    with deps.uow(None) as unit:
        state = repository.throttle_state(unit, since=attempt.at - THROTTLE_WINDOW)
        wait = retry_after_seconds(
            failures=state.failures,
            last_failure_at=state.last_failure_at,
            now=attempt.at,
        )
        owner = None
        if wait == 0 and is_valid_login(login):
            owner = repository.signin_lookup(unit, login)
    if wait > 0:
        attempt.record_failure("throttled")
        raise too_many_attempts(wait)

    # Argon2 runs outside any transaction. An unknown login costs the same verify.
    stored_hash = DUMMY_HASH if owner is None else owner.password_hash
    verified = owner if verify_password(stored_hash, req.password) else None
    second = _second_factor(deps, verified, req, attempt.at)
    if verified is None:
        attempt.record_failure("bad_credentials")
        raise sign_in_failed()
    if second is None:
        attempt.record_failure("bad_code")
        raise sign_in_failed()

    token = new_session_token()
    opening = SessionOpening(
        session_id=new_id(),
        owner_id=verified.owner_id,
        token_hash=hash_session_token(token),
        at=attempt.at,
        absolute_expires_at=attempt.at + deps.session_absolute,
        totp_step=second.totp_step,
        recovery_code_id=second.recovery_code_id,
        user_agent_class=classify_user_agent(user_agent),
        attempt_id=new_id(),
        login_hash=attempt.login_hash,
        audit_id=new_id(),
        correlation_id=attempt.correlation_id,
    )
    try:
        with deps.uow(None) as unit:
            repository.open_session(unit, opening)
            unit.commit()
    except SignInRefused:
        attempt.record_failure("bad_code")
        raise sign_in_failed() from None

    return SignInOutcome(
        session_token=token,
        view=SessionView(
            session_id=opening.session_id,
            login=login,
            csrf_token=csrf_token_for(token, deps.csrf_key),
            absolute_expires_at=opening.absolute_expires_at,
            step_up_valid_until=None,
        ),
    )


# --- Admin ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OwnerCreated:
    """What `create_owner` returns. The CLI shows it once and keeps nothing."""

    owner_id: UUID
    login: str
    totp_secret: str
    provisioning_uri: str
    recovery_codes: list[str]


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
