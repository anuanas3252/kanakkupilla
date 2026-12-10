"""TOTP with a replay guard (DELIVERY Appendix C, call 10; SR-12).

The code is SHA-1, 6 digits, with a 30-second step (RFC 6238). A code is accepted for
the current step and one step either side. A step can be used once: the caller stores
the step this module returns and passes it back as `last_used_step`.

TOTP re-enrolment keeps a new secret pending for `TOTP_ENROLMENT_TTL`, sealed with
`totp_enrolment_aad`, until a code of it confirms it.
"""

import hmac
from datetime import datetime, timedelta
from typing import Final
from uuid import UUID

import pyotp

TOTP_ISSUER: Final = "Kanakkupilla"
TOTP_STEP_SECONDS: Final = 30
TOTP_DIGITS: Final = 6
TOTP_SECRET_LENGTH: Final = 32  # base32 characters, which is 160 bits
# How long a pending TOTP enrolment can be confirmed: `start <= now < start + TTL`.
TOTP_ENROLMENT_TTL: Final = timedelta(minutes=10)

_WINDOW: Final = (-1, 0, 1)


def new_totp_secret() -> str:
    """Return a new random base32 secret of 160 bits."""
    return pyotp.random_base32(TOTP_SECRET_LENGTH)


def totp_aad(owner_id: UUID) -> bytes:
    """Return the AAD that binds an owner's sealed TOTP secret to that owner.

    The secret is stored in `identity.owners.totp_secret_ct` as
    `Sealer.seal(secret.encode("ascii"), aad=totp_aad(owner_id))`. The sealed plaintext
    is the base32 secret from `new_totp_secret`, as ASCII bytes. Opening it takes the
    same AAD and gives `.decode("ascii")` back. Create-owner seals with it, and sign-in
    and TOTP re-enrolment open and re-seal with it, so the form lives here once.
    """
    return owner_id.bytes + b"/totp"


def totp_enrolment_aad(owner_id: UUID, enrolment_id: UUID) -> bytes:
    """Return the AAD that binds a PENDING secret to its owner and its enrolment.

    `identity.totp_enrolments.secret_ct` is
    `Sealer.seal(secret.encode("ascii"), aad=totp_enrolment_aad(owner_id, id))`. It
    differs from `totp_aad`, so a pending secret can never be opened as the owner's
    active one, nor as another enrolment's. Confirming opens it with this AAD and seals
    the secret again with `totp_aad`.
    """
    return owner_id.bytes + b"/totp-enrolment/" + enrolment_id.bytes


def provisioning_uri(secret: str, login: str) -> str:
    """Return the `otpauth://` URI that an authenticator app reads from a QR code."""
    return pyotp.TOTP(secret).provisioning_uri(name=login, issuer_name=TOTP_ISSUER)


def match_totp_step(
    secret: str, code: str, *, now: datetime, last_used_step: int | None
) -> int | None:
    """Return the step that `code` proves, or None when it proves nothing.

    The steps checked are `t - 1`, `t`, and `t + 1`, where `t` is the step of `now`. A
    step is accepted only when it is greater than `last_used_step`, so a code cannot be
    used twice and an older code cannot be used after a newer one. When two steps give
    the same code, the later step is returned, which blocks the most replays.

    A malformed code returns None and never raises. `now` must be timezone-aware.
    """
    if now.tzinfo is None:
        message = "now must be timezone-aware"
        raise ValueError(message)
    # `hmac.compare_digest` accepts only ASCII text. `isdigit` alone is also true for
    # other scripts' digits, so check `isascii` first.
    if len(code) != TOTP_DIGITS or not code.isascii() or not code.isdigit():
        return None

    verifier = pyotp.TOTP(secret)  # pyotp defaults: SHA-1, 6 digits, 30-second step
    current = int(now.timestamp() // TOTP_STEP_SECONDS)
    matched: int | None = None
    for offset in _WINDOW:
        step = current + offset
        if step < 0 or (last_used_step is not None and step <= last_used_step):
            continue
        # Every candidate is compared, so timing does not show which step matched.
        expected = verifier.at(step * TOTP_STEP_SECONDS)
        if hmac.compare_digest(expected, code):
            matched = step
    return matched
