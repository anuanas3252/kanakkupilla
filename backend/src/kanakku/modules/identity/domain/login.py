"""Login names (DELIVERY Appendix C, call 10; Global Constraints, Credentials).

A login is NFKC-normalised, trimmed, and casefolded. It must then match
`^[a-z0-9][a-z0-9._-]{2,63}$`. The stored login is always the normalised form, so two
spellings of one name cannot become two accounts.

Sign-in folds whatever was typed with `fold_login` and does not reject a login that
breaks the pattern: such a login names no owner, so it fails like any unknown login.
"""

import hashlib
import hmac
import re
import unicodedata
from typing import Final

from kanakku.kernel.errors import FieldError, ValidationFailed

LOGIN_PATTERN: Final = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}")
# The fingerprint key is an HKDF subkey of the app key, so it is 32 bytes.
MIN_FINGERPRINT_KEY_SIZE: Final = 32

_INVALID_LOGIN_MESSAGE: Final = (
    "Use 3 to 64 letters, digits, dots, underscores, or hyphens, "
    "starting with a letter or digit."
)


def fold_login(raw: str) -> str:
    """Return the login as stored: NFKC, then trimmed, then casefolded. No check.

    NFKC runs first, so full-width letters and ideographic spaces fold to ASCII before
    the trim and the casefold.
    """
    return unicodedata.normalize("NFKC", raw).strip().casefold()


def is_valid_login(login: str) -> bool:
    """Whether a folded login matches the login pattern."""
    # fullmatch, not `$`, which would also match before a trailing newline.
    return LOGIN_PATTERN.fullmatch(login) is not None


def normalize_login(raw: str) -> str:
    """Return the canonical login, or raise `ValidationFailed` (`invalid_login`).

    The error never carries the input: a mistyped password can land in this field.
    """
    login = fold_login(raw)
    if not is_valid_login(login):
        raise ValidationFailed(
            errors=[FieldError(("login",), "invalid_login", _INVALID_LOGIN_MESSAGE)]
        )
    return login


def login_fingerprint(login: str, key: bytes) -> bytes:
    """Return HMAC-SHA256 of a folded login under `key` (32 bytes).

    A sign-in attempt stores this instead of the typed text. It is keyed, so a password
    typed into the login field cannot be found again from a database backup by hashing
    a dictionary. The key is `derive_key(app_key, b"login-fingerprint")`.

    Text with no UTF-8 form (a lone surrogate) is encoded with `surrogatepass`, so any
    typed login has a fingerprint and this never raises for one.
    """
    if len(key) < MIN_FINGERPRINT_KEY_SIZE:
        message = f"fingerprint key must be at least {MIN_FINGERPRINT_KEY_SIZE} bytes"
        raise ValueError(message)
    data = login.encode("utf-8", "surrogatepass")
    return hmac.new(key, data, hashlib.sha256).digest()
