"""The CSRF synchronizer token (ARCHITECTURE 11.2, SR-05, SR-12).

The token is bound to the session: it is
`base64url(HMAC-SHA256(csrf_key, session_token))` without padding, where `csrf_key` is
`derive_key(app_key, b"csrf")`. The server stores nothing for it. Sign-in hands it to
the browser, which sends it back in the `X-CSRF-Token` header on every unsafe request,
and the security gate recomputes and compares it in constant time.

Nothing here logs, and no error message carries a token or the key.
"""

import base64
import hashlib
import hmac
from typing import Final

from kanakku.platform.security.crypto import KEY_SIZE, derive_key

CSRF_HEADER: Final = "X-CSRF-Token"
CSRF_KEY_PURPOSE: Final = b"csrf"


def _check_key(key: bytes) -> None:
    if len(key) < KEY_SIZE:
        message = f"csrf key must be at least {KEY_SIZE} bytes"
        raise ValueError(message)


def derive_csrf_key(master_key: bytes) -> bytes:
    """The CSRF key: the app key's subkey for the purpose `b"csrf"` (HKDF-SHA256)."""
    return derive_key(master_key, CSRF_KEY_PURPOSE)


def csrf_token_for(session_token: str, key: bytes) -> str:
    """Return the CSRF token of a session: unpadded base64url of HMAC-SHA256."""
    _check_key(key)
    mac = hmac.new(key, session_token.encode("utf-8"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def csrf_matches(session_token: str, presented: str | None, key: bytes) -> bool:
    """True only if `presented` is exactly the CSRF token of `session_token`.

    The comparison runs in constant time (SR-12). A missing, empty, or malformed value,
    including text that is not ASCII, is False and never raises.
    """
    expected = csrf_token_for(session_token, key).encode("ascii")
    if not presented:
        return False
    # The expected token is ASCII, and UTF-8 encodes every other character as bytes
    # above 0x7F, so only the exact token can compare equal. `surrogatepass` lets a
    # lone surrogate encode instead of raising.
    return hmac.compare_digest(expected, presented.encode("utf-8", "surrogatepass"))
