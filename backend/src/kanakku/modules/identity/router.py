"""Identity routes (ARCHITECTURE 6.2): parse, call a command or query, map the result.

The router carries its whole prefix, `/api/v1/auth`, so each route's template is its
full path: the security gate decides that a route is public by that template, and a
route nested under another prefix would not match it (the gate then fails closed).
`build_app` includes the router behind the gate. `POST /api/v1/auth/sign-in` is in
`PUBLIC_ROUTES`, so the gate checks only its `Origin` and maintenance mode. Every other
route here needs a session, and an unsafe one needs the CSRF token as well; only
`POST /api/v1/auth/sign-out` also works in maintenance mode (`MAINTENANCE_EXEMPT`).
The credential changes also need a step-up in the last 5 minutes (`require_step_up`,
which gives 401 `step_up_required` otherwise; SR-32).

Every route names its `operation_id`, which the generated web client uses.
"""

from datetime import timedelta
from typing import Annotated, Final
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response

from kanakku.kernel.errors import Unauthenticated
from kanakku.modules.identity import commands, queries
from kanakku.modules.identity.deps import IdentityDeps, get_identity_deps
from kanakku.modules.identity.public.schemas import (
    PasswordChangeRequest,
    RecoveryCodesView,
    RevokeAllRequest,
    SessionList,
    SessionView,
    SignInRequest,
    StepUpRequest,
    TotpConfirmRequest,
    TotpEnrolmentView,
)
from kanakku.platform.security.principal import Principal
from kanakku.platform.security.session import SESSION_COOKIE
from kanakku.platform.web.dependencies import current_principal, require_step_up

_ONE_SECOND: Final = timedelta(seconds=1)
# The header that expires the session cookie. A browser accepts a `__Host-` cookie, even
# an expiring one, only with `Secure` and `Path=/` and without `Domain`.
_CLEAR_SESSION_COOKIE: Final = (
    f"{SESSION_COOKIE}=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Lax"
)

router = APIRouter(prefix="/api/v1/auth")


@router.post("/sign-in", operation_id="signIn")
def sign_in(
    body: SignInRequest,
    request: Request,
    response: Response,
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> SessionView:
    """Sign in with the login, the password, and a TOTP or recovery code.

    On success the session token goes only into the `__Host-kp_session` cookie
    (`Secure`, `HttpOnly`, `SameSite=Lax`, `Path=/`, no `Domain`), which lives as long
    as the session's absolute lifetime. The body holds the session's CSRF token. Every
    credential or code failure is the same 401 `Sign-in failed.`; a throttled attempt
    is 429 with `Retry-After`.

    A plain `def`: FastAPI runs it in its thread pool, because Argon2 and the database
    calls block.
    """
    outcome = commands.sign_in(deps, body, user_agent=request.headers.get("user-agent"))
    response.set_cookie(
        SESSION_COOKIE,
        outcome.session_token,
        max_age=deps.session_absolute // _ONE_SECOND,
        path="/",
        secure=True,
        httponly=True,
        samesite="lax",
    )
    # The body holds the CSRF token: no cache may keep it.
    response.headers["Cache-Control"] = "no-store"
    return outcome.view


def _session_token(request: Request) -> str:
    """The session token the gate read from the cookie. Without one: unauthenticated."""
    token = getattr(request.state, "session_token", None)
    if not isinstance(token, str):
        raise Unauthenticated()
    return token


def _clear_session_cookie(response: Response) -> None:
    response.headers.append("set-cookie", _CLEAR_SESSION_COOKIE)


@router.get("/session", operation_id="getSession")
def get_session(
    request: Request,
    response: Response,
    principal: Annotated[Principal, Depends(current_principal)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> SessionView:
    """The caller's session: its CSRF token (the one sign-in returned), its absolute
    expiry, and the end of its step-up window, if one is open.

    The body holds the CSRF token, so no cache may keep it.
    """
    response.headers["Cache-Control"] = "no-store"
    return queries.current_session(deps, principal, _session_token(request))


@router.post("/sign-out", operation_id="signOut", status_code=204)
def sign_out(
    response: Response,
    principal: Annotated[Principal, Depends(current_principal)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> None:
    """Revoke the caller's session and expire its cookie. It works in maintenance."""
    commands.sign_out(deps, principal)
    _clear_session_cookie(response)


@router.get("/sessions", operation_id="listSessions")
def list_sessions(
    principal: Annotated[Principal, Depends(current_principal)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> SessionList:
    """The owner's live sessions, newest activity first, at most 100.

    `current` marks the session that sent the request. No token or hash is returned.
    """
    return queries.list_sessions(deps, principal)


@router.post("/sessions/revoke-all", operation_id="revokeAllSessions", status_code=204)
def revoke_all_sessions(
    body: RevokeAllRequest,
    response: Response,
    principal: Annotated[Principal, Depends(current_principal)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> None:
    """Revoke the owner's sessions. With `keep_current` (the default) the caller's own
    session stays; without it the caller is signed out too, and its cookie expires.
    """
    commands.revoke_sessions(deps, principal, keep_current=body.keep_current)
    if not body.keep_current:
        _clear_session_cookie(response)


@router.post("/step-up", operation_id="stepUp", status_code=204)
def step_up(
    body: StepUpRequest,
    principal: Annotated[Principal, Depends(current_principal)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> None:
    """Prove the password and a fresh TOTP code again. For the next 5 minutes the
    session may do what needs step-up.

    A wrong password or code is the same 401 `Sign-in failed.` as at sign-in and counts
    for the same throttle; a throttled attempt is 429 with `Retry-After`.

    A plain `def`: FastAPI runs it in its thread pool, because Argon2 and the database
    calls block.
    """
    commands.step_up(deps, principal, body)


# --- Credential changes: step-up required ---------------------------------------------


@router.post("/password", operation_id="changePassword", status_code=204)
def change_password(
    body: PasswordChangeRequest,
    principal: Annotated[Principal, Depends(require_step_up)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> None:
    """Replace the password. Every other session ends; this one goes on.

    The new password is 12 to 1,024 characters after NFKC (422 `too_short` or
    `too_long` at `new_password` otherwise). A plain `def`: Argon2 blocks.
    """
    commands.change_password(deps, principal, body)


@router.post("/recovery-codes", operation_id="regenerateRecoveryCodes")
def regenerate_recovery_codes(
    response: Response,
    principal: Annotated[Principal, Depends(require_step_up)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> RecoveryCodesView:
    """Replace every recovery code with 10 new ones, shown in this response only.

    Every other session ends; this one goes on. A plain `def`: Argon2 blocks.
    """
    # The body holds the codes: no cache may keep it.
    response.headers["Cache-Control"] = "no-store"
    return commands.regenerate_recovery_codes(deps, principal)


@router.post("/totp/enrolments", operation_id="startTotpEnrolment", status_code=201)
def start_totp_enrolment(
    response: Response,
    principal: Annotated[Principal, Depends(require_step_up)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> TotpEnrolmentView:
    """Start a TOTP re-enrolment: a new secret, shown in this response only, that a
    code must confirm within 10 minutes. Nothing changes until then."""
    # The body holds the secret: no cache may keep it.
    response.headers["Cache-Control"] = "no-store"
    return commands.start_totp_enrolment(deps, principal)


@router.post(
    "/totp/enrolments/{enrolment_id}/confirm",
    operation_id="confirmTotpEnrolment",
    status_code=204,
)
def confirm_totp_enrolment(
    enrolment_id: UUID,
    body: TotpConfirmRequest,
    principal: Annotated[Principal, Depends(require_step_up)],
    deps: Annotated[IdentityDeps, Depends(get_identity_deps)],
) -> None:
    """Confirm a TOTP re-enrolment with a current code of the new secret.

    The new secret replaces the old one, and every other session ends. An unknown
    enrolment is 404 and an expired one 409 `enrolment_expired`. A wrong code is the
    same 401 `Sign-in failed.` as a failed step-up and counts for the same throttle
    (429 with `Retry-After`); the enrolment stays pending.
    """
    commands.confirm_totp_enrolment(deps, principal, enrolment_id, body)
