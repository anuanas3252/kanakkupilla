"""Login names (DELIVERY Appendix C, call 10; Global Constraints, Credentials).

A login is NFKC-normalised, trimmed, and casefolded. It must then match
`^[a-z0-9][a-z0-9._-]{2,63}$`. The stored login is always the normalised form, so two
spellings of one name cannot become two accounts.
"""

import hashlib
import re
import unicodedata
from typing import Final

from kanakku.kernel.errors import FieldError, ValidationFailed

LOGIN_PATTERN: Final = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}")

_INVALID_LOGIN_MESSAGE: Final = (
    "Use 3 to 64 letters, digits, dots, underscores, or hyphens, "
    "starting with a letter or digit."
)


def normalize_login(raw: str) -> str:
    """Return the canonical login, or raise `ValidationFailed` (`invalid_login`).

    NFKC runs first, so full-width letters and ideographic spaces fold to ASCII before
    the trim and the casefold. The error never carries the input: a mistyped password
    can land in this field.
    """
    login = unicodedata.normalize("NFKC", raw).strip().casefold()
    # fullmatch, not `$`, which would also match before a trailing newline.
    if LOGIN_PATTERN.fullmatch(login) is None:
        raise ValidationFailed(
            errors=[FieldError(("login",), "invalid_login", _INVALID_LOGIN_MESSAGE)]
        )
    return login


def login_fingerprint(normalized: str) -> bytes:
    """Return the SHA-256 of a normalised login.

    A failed sign-in stores this instead of the typed text, so the audit trail can group
    attempts by login without keeping what was typed.
    """
    return hashlib.sha256(normalized.encode("utf-8")).digest()
