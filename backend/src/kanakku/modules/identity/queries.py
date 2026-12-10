"""Identity queries: the current session and the session list (Task 19).

Both run under the caller's principal, so row-level security scopes them to the owner,
and the repository also names the owner and the session in each `WHERE`. A query never
returns a session token or its hash. The CSRF token of the current session is
recomputed from the session token the request carries: the server stores nothing for
it, so it is the same one sign-in handed out.

A session that was revoked between the gate and the query gives the same 401 as a
request without a session.
"""

from kanakku.kernel.errors import Unauthenticated
from kanakku.modules.identity import repository
from kanakku.modules.identity.deps import IdentityDeps, session_id_of
from kanakku.modules.identity.domain.sessions import step_up_valid_until
from kanakku.modules.identity.public.schemas import (
    MAX_SESSIONS_LISTED,
    SessionList,
    SessionListItem,
    SessionView,
)
from kanakku.platform.security.csrf import csrf_token_for
from kanakku.platform.security.principal import Principal
from kanakku.platform.web.dependencies import STEP_UP_WINDOW


def current_session(
    deps: IdentityDeps, principal: Principal, session_token: str
) -> SessionView:
    """The caller's session: its CSRF token, its expiry, and its step-up window.

    `step_up_valid_until` is the end of the open step-up window, or None when there is
    none (never stepped up, or the 5 minutes have passed).
    """
    session_id = session_id_of(principal)
    now = deps.clock.now()
    with deps.uow(principal) as unit:
        found = repository.own_session(
            unit, owner_id=principal.owner_id, session_id=session_id
        )
    if found is None:
        raise Unauthenticated()
    return SessionView(
        session_id=session_id,
        login=found.login,
        csrf_token=csrf_token_for(session_token, deps.csrf_key),
        absolute_expires_at=found.absolute_expires_at,
        step_up_valid_until=step_up_valid_until(found.step_up_at, now, STEP_UP_WINDOW),
    )


def list_sessions(deps: IdentityDeps, principal: Principal) -> SessionList:
    """The owner's live sessions, newest `last_seen_at` first, at most 100.

    Live means what `resolve_session` accepts: not revoked, before the absolute
    expiry, and within the idle time. `current` marks the caller's own session.
    """
    session_id = session_id_of(principal)
    now = deps.clock.now()
    with deps.uow(principal) as unit:
        listed = repository.live_sessions(
            unit,
            owner_id=principal.owner_id,
            now=now,
            idle=deps.session_idle,
            limit=MAX_SESSIONS_LISTED,
        )
    return SessionList(
        items=[
            SessionListItem(
                session_id=item.session_id,
                created_at=item.created_at,
                last_seen_at=item.last_seen_at,
                user_agent_class=item.user_agent_class,
                current=item.session_id == session_id,
            )
            for item in listed
        ]
    )
