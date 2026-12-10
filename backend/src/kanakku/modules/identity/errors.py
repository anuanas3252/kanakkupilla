"""Identity error helpers (ARCHITECTURE 6.2; SR-12, Global Constraints).

Every credential or code failure of sign-in, and later of step-up, is the same error:
401 `unauthenticated` with the detail `Sign-in failed.`. Whether the login, the
password, or the code was wrong, or a code was replayed, the caller cannot tell. Only a
throttled attempt differs: 429 with `Retry-After`, which shows nothing about the
account because the throttle counts failures whatever login was typed.
"""

from typing import Final

from kanakku.kernel.errors import RateLimited, Unauthenticated

SIGN_IN_FAILED: Final = "Sign-in failed."
TOO_MANY_ATTEMPTS: Final = "Too many failed attempts. Try again later."

# The SQLSTATEs with which `identity.open_session` refuses a sign-in (migrations 0003
# and 0004).
TOTP_REPLAY: Final = "KP001"
RECOVERY_CODE_USED: Final = "KP002"
CREDENTIALS_CHANGED: Final = "KP003"


class SignInRefused(Exception):
    """`identity.open_session` refused the sign-in: the TOTP step was already used
    (KP001), the recovery code was already burnt (KP002), or a credential change
    committed after sign-in read the credentials it checked (KP003).

    The repository raises it; the sign-in command records the failure and raises
    `sign_in_failed()`. It never reaches a client as itself.
    """


def sign_in_failed() -> Unauthenticated:
    """The one error for every credential or code failure."""
    return Unauthenticated(SIGN_IN_FAILED)


def too_many_attempts(retry_after: int) -> RateLimited:
    """The error for an attempt the throttle refuses. `retry_after` is in seconds."""
    return RateLimited(TOO_MANY_ATTEMPTS, retry_after=retry_after)
