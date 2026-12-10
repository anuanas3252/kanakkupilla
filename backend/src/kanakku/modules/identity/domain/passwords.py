"""Password rules (SEC-04; DELIVERY Appendix C, call 10).

A password is 12 to 1,024 characters after NFKC. It is hashed with Argon2id at the
argon2-cffi defaults. Callers run `validate_new_password` before `hash_password`.
Nothing here puts a password or a hash in an exception message.
"""

import secrets
import unicodedata
from typing import Final

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from kanakku.kernel.errors import FieldError, ValidationFailed

MIN_PASSWORD_LENGTH: Final = 12
MAX_PASSWORD_LENGTH: Final = 1024

_HASHER: Final = PasswordHasher()


def normalize_password(pw: str) -> str:
    """Apply NFKC, so a password has one form however the keyboard composed it."""
    return unicodedata.normalize("NFKC", pw)


def _can_encode(text: str) -> bool:
    """Return False for text that has no UTF-8 form, such as a lone surrogate."""
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _rejected(field: str, code: str, message: str) -> ValidationFailed:
    return ValidationFailed(errors=[FieldError((field,), code, message)])


def _check_not_too_long(normalized: str, field: str) -> None:
    if len(normalized) > MAX_PASSWORD_LENGTH:
        raise _rejected(
            field, "too_long", f"Use at most {MAX_PASSWORD_LENGTH:,} characters."
        )


def validate_new_password(pw: str, *, field: str = "new_password") -> None:
    """Raise `ValidationFailed` unless the password meets the length rules after NFKC.

    The codes are `too_short`, `too_long`, and `invalid_characters` (text that cannot
    be encoded as UTF-8). `field` names the input in the error.
    """
    normalized = normalize_password(pw)
    if len(normalized) < MIN_PASSWORD_LENGTH:
        raise _rejected(
            field, "too_short", f"Use at least {MIN_PASSWORD_LENGTH} characters."
        )
    _check_not_too_long(normalized, field)
    if not _can_encode(normalized):
        raise _rejected(field, "invalid_characters", "Use only valid characters.")


def validate_password_length(pw: str, *, field: str = "password") -> None:
    """Raise `ValidationFailed` (`too_long`) for a password over the limit after NFKC.

    Sign-in runs this before Argon2, so an oversized password gets a 422 and costs no
    hash. It checks only the upper limit: a short password cannot be the owner's, so it
    fails the password check like any other wrong one.
    """
    _check_not_too_long(normalize_password(pw), field)


def hash_password(pw: str) -> str:
    """Return the Argon2id hash of the NFKC form. Validate the password first."""
    return _HASHER.hash(normalize_password(pw))


def verify_password(stored_hash: str, pw: str) -> bool:
    """Return True only when `pw` matches `stored_hash`.

    It returns False, and never raises, for a mismatch, an invalid hash, or input that
    could not have been set: longer than `MAX_PASSWORD_LENGTH` after NFKC, or not
    encodable. Oversized input is refused before Argon2 runs, so a long body cannot be
    used to burn CPU and memory.
    """
    normalized = normalize_password(pw)
    if len(normalized) > MAX_PASSWORD_LENGTH or not _can_encode(normalized):
        return False
    # argon2-cffi encodes the hash as ASCII outside the errors it documents, so a stored
    # value with any other character would raise UnicodeEncodeError. It is not a hash.
    if not stored_hash.isascii():
        return False
    try:
        return _HASHER.verify(stored_hash, normalized)
    except VerificationError, InvalidHashError:
        # VerificationError covers VerifyMismatchError.
        return False


# A well-formed hash of a random value that nobody holds. Sign-in verifies against it
# when no owner matches, so a wrong login costs the same time as a wrong password. It is
# built with the same hasher as real hashes, so it always has their cost parameters.
DUMMY_HASH: Final[str] = _HASHER.hash(secrets.token_urlsafe(32))
