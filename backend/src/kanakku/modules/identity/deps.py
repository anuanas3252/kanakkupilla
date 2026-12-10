"""What the identity commands need, wired once at start-up (Task 18).

`build_app` builds one `IdentityDeps` and sets it on `app.state.identity`. A route takes
it with `Depends(get_identity_deps)` and passes it to a command.
"""

from dataclasses import dataclass, field
from datetime import timedelta
from typing import Final
from uuid import UUID

from fastapi import Request

from kanakku.kernel.clock import Clock
from kanakku.kernel.errors import Unauthenticated
from kanakku.platform.db.uow import UowFactory
from kanakku.platform.security.crypto import KEY_SIZE, Sealer
from kanakku.platform.security.principal import Principal

_ONE_SECOND: Final = timedelta(seconds=1)


@dataclass(frozen=True, slots=True)
class IdentityDeps:
    """The identity module's collaborators and settings.

    - `uow`: units of work on the kanakku_api engine.
    - `sealer`: opens the sealed TOTP secret.
    - `csrf_key`: `derive_key(app_key, b"csrf")`, the gate's key too.
    - `fingerprint_key`: `derive_key(app_key, b"login-fingerprint")`, which keys the
      login fingerprint of each sign-in attempt.
    - `session_idle`, `session_absolute`: the session lifetimes from the settings.
    """

    uow: UowFactory
    clock: Clock
    sealer: Sealer
    csrf_key: bytes = field(repr=False)
    session_idle: timedelta
    session_absolute: timedelta
    fingerprint_key: bytes = field(repr=False)

    def __post_init__(self) -> None:
        for name, key in (
            ("csrf key", self.csrf_key),
            ("fingerprint key", self.fingerprint_key),
        ):
            if len(key) < KEY_SIZE:
                message = f"{name} must be at least {KEY_SIZE} bytes"
                raise ValueError(message)
        if self.session_idle < _ONE_SECOND or self.session_absolute < _ONE_SECOND:
            message = "session lifetimes must be at least one second"
            raise ValueError(message)


def get_identity_deps(request: Request) -> IdentityDeps:
    """The app's `IdentityDeps`. A missing one is a wiring bug: it raises, so a 500."""
    deps = getattr(request.app.state, "identity", None)
    if not isinstance(deps, IdentityDeps):
        message = "app.state.identity is not an IdentityDeps"
        raise TypeError(message)
    return deps


def session_id_of(principal: Principal) -> UUID:
    """The session a request runs in. A principal without one is not a session's.

    A session principal always has a session ID; a job principal has none and never
    reaches a session route, so for it this is the same 401 as no session at all.
    """
    if principal.session_id is None:
        raise Unauthenticated()
    return principal.session_id
