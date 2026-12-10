"""Recovery codes (SEC-04, ACC-02; DELIVERY Appendix C, call 10).

The owner holds 10 single-use codes of the form `abcd-efgh-ijkl`: 12 characters from the
base32 alphabet (60 bits each). The store keeps only an Argon2id hash of each code.
"""

import re
import secrets
import unicodedata
from collections.abc import Sequence
from typing import Final

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from kanakku.modules.identity.domain.passwords import DUMMY_HASH

RECOVERY_CODE_COUNT: Final = 10

_ALPHABET: Final = "abcdefghijklmnopqrstuvwxyz234567"
_GROUP_SIZE: Final = 4
_GROUPS: Final = 3
_CODE_LENGTH: Final = _GROUP_SIZE * _GROUPS
_CODE_PATTERN: Final = re.compile(r"[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}")
_SEPARATORS: Final = re.compile(r"[\s-]+")

_HASHER: Final = PasswordHasher()


def _new_code() -> str:
    characters = [secrets.choice(_ALPHABET) for _ in range(_CODE_LENGTH)]
    groups = [
        "".join(characters[start : start + _GROUP_SIZE])
        for start in range(0, _CODE_LENGTH, _GROUP_SIZE)
    ]
    return "-".join(groups)


def new_recovery_codes(count: int = RECOVERY_CODE_COUNT) -> list[str]:
    """Return `count` distinct new codes. Show them once and store only hashes."""
    codes: list[str] = []
    while len(codes) < count:
        code = _new_code()
        if code not in codes:  # a repeat is astronomically unlikely, but never ship one
            codes.append(code)
    return codes


def normalize_recovery_code(raw: str) -> str:
    """Return the canonical spelling of a typed code.

    It applies NFKC, casefolds, and drops whitespace and hyphens. Twelve characters
    left are regrouped as `abcd-efgh-ijkl`, so a code typed with spaces or without a
    separator still matches. Any other length comes back without separators, so it
    matches no stored code.
    """
    squeezed = _SEPARATORS.sub("", unicodedata.normalize("NFKC", raw).casefold())
    if len(squeezed) != _CODE_LENGTH:
        return squeezed
    return "-".join(
        squeezed[start : start + _GROUP_SIZE]
        for start in range(0, _CODE_LENGTH, _GROUP_SIZE)
    )


def hash_recovery_code(code: str) -> str:
    """Return the Argon2id hash of the canonical form of a code."""
    return _HASHER.hash(normalize_recovery_code(code))


def verify_recovery_code(stored_hash: str, code: str) -> bool:
    """Return True only when `code` is the code that `stored_hash` was made from.

    It returns False, and never raises, for a wrong code, a malformed code, or an
    invalid hash. A malformed code is refused before Argon2 runs.
    """
    canonical = normalize_recovery_code(code)
    if _CODE_PATTERN.fullmatch(canonical) is None:
        return False
    # argon2-cffi encodes the hash as ASCII outside the errors it documents, so a stored
    # value with any other character would raise UnicodeEncodeError. It is not a hash.
    if not stored_hash.isascii():
        return False
    try:
        return _HASHER.verify(stored_hash, canonical)
    except VerificationError, InvalidHashError:
        return False


def match_recovery_code[K](candidates: Sequence[tuple[K, str]], code: str) -> K | None:
    """Return the key of the `(key, stored_hash)` pair that `code` matches, or None.

    The work is the same whatever the outcome. `code` is verified against every
    candidate, and against `DUMMY_HASH` for each one missing up to
    `RECOVERY_CODE_COUNT`, and a match does not end the loop. So the time taken shows
    neither which code matched nor how many unused codes are left, and sign-in, which
    passes no candidates when the password was wrong, takes as long either way. A
    malformed code costs no Argon2 at all, whatever the candidates.
    """
    padding = max(0, RECOVERY_CODE_COUNT - len(candidates))
    stored: list[tuple[K | None, str]] = [*candidates, *[(None, DUMMY_HASH)] * padding]
    matched: K | None = None
    for key, stored_hash in stored:
        if verify_recovery_code(stored_hash, code) and matched is None:
            matched = key
    return matched
