"""Identity routes (ARCHITECTURE 6.2): parse, call a command or query, map the result.

The router carries its whole prefix, `/api/v1/auth`, so each route's template is its
full path: the security gate decides that a route is public by that template, and a
route nested under another prefix would not match it (the gate then fails closed).
`build_app` includes the router behind the gate. `POST /api/v1/auth/sign-in` is in
`PUBLIC_ROUTES`, so the gate checks only its `Origin` and maintenance mode.

Every route names its `operation_id`, which the generated web client uses.
"""

from datetime import timedelta
from typing import Annotated, Final

from fastapi import APIRouter, Depends, Request, Response

from kanakku.modules.identity import commands
from kanakku.modules.identity.deps import IdentityDeps, get_identity_deps
from kanakku.modules.identity.public.schemas import SessionView, SignInRequest
from kanakku.platform.security.session import SESSION_COOKIE

_ONE_SECOND: Final = timedelta(seconds=1)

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
