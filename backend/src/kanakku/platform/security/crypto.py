"""Field sealing (AES-256-GCM with versioned keys) and key derivation (HKDF-SHA256).

SR-11: library primitives only. Nothing here logs, and no error message carries key
material, plaintext, or ciphertext.

Sealed blob layout: one version byte, a 12-byte random nonce, then the AES-GCM
ciphertext followed by the 16-byte tag. The caller binds a blob to its context with the
associated data (AAD), for example the owner ID and the field name. The AAD must not be
empty.

One raw ring key never serves two purposes. Sealing uses the subkey
`derive_key(ring_key, b"seal")`, and other consumers derive their own subkeys from
`Sealer.master_key()`, for example `derive_key(master, b"csrf")`.
"""

import base64
import os
import re
from collections.abc import Mapping

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from pydantic import SecretStr

KEY_SIZE = 32
NONCE_SIZE = 12
TAG_SIZE = 16
MAX_KEY_VERSION = 255  # The version is stored in one byte.

_VERSION_TEXT = re.compile(r"[0-9]{1,3}")
_HKDF_INFO_PREFIX = b"kanakku/"
_SEAL_PURPOSE = b"seal"


class DecryptionFailed(Exception):
    """A blob could not be opened.

    The message is fixed on purpose. A wrong key, a wrong AAD, a tampered blob, a
    truncated blob, and an unknown key version all look the same to the caller.
    """


_FAILED_MESSAGE = "decryption failed"


def _check_version(version: int) -> None:
    if not 1 <= version <= MAX_KEY_VERSION:
        raise ValueError(f"key version must be between 1 and {MAX_KEY_VERSION}")


def _check_aad(aad: bytes) -> None:
    # Also catches None at runtime. An empty AAD would bind the blob to nothing.
    if not aad:
        raise ValueError("aad must not be empty")


def parse_key_ring(text: str) -> tuple[dict[int, bytes], int]:
    """Parse the app key file and return the keys by version and the current version.

    Each non-blank line is `<version>:<base64>`. The version is an integer from 1 to
    255, and the base64 text decodes to exactly 32 bytes. Versions must be unique. The
    current version is the highest. Errors name the line number only, never the line.
    """
    keys: dict[int, bytes] = {}
    for number, raw_line in enumerate(text.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        version_text, separator, key_text = line.partition(":")
        if not separator:
            raise ValueError(f"key ring line {number}: missing ':' separator")
        if not _VERSION_TEXT.fullmatch(version_text):
            raise ValueError(f"key ring line {number}: invalid key version")
        version = int(version_text)
        if not 1 <= version <= MAX_KEY_VERSION:
            raise ValueError(f"key ring line {number}: invalid key version")
        if version in keys:
            raise ValueError(f"key ring line {number}: duplicate key version")
        try:
            key = base64.b64decode(key_text, validate=True)
        except ValueError:  # binascii.Error is a ValueError
            raise ValueError(f"key ring line {number}: invalid base64") from None
        if len(key) != KEY_SIZE:
            raise ValueError(f"key ring line {number}: key must be {KEY_SIZE} bytes")
        keys[version] = key
    if not keys:
        raise ValueError("key ring has no keys")
    return keys, max(keys)


def derive_key(master: bytes, purpose: bytes) -> bytes:
    """Derive a 32-byte subkey for one purpose with HKDF-SHA256 (no salt).

    `info` is `b"kanakku/" + purpose`, so different purposes give unrelated keys.
    """
    return HKDF(
        algorithm=hashes.SHA256(),
        length=KEY_SIZE,
        salt=None,
        info=_HKDF_INFO_PREFIX + purpose,
    ).derive(master)


class Sealer:
    """Seals and opens fields with AES-256-GCM under a ring of versioned keys.

    `seal` always uses the current version. `open` accepts any version in the ring, so
    blobs sealed before a rotation stay readable until they are re-sealed. Each ring key
    is used only to derive its sealing subkey (`derive_key(key, b"seal")`), which is
    computed once per version when the `Sealer` is built.
    """

    __slots__ = ("_ciphers", "_current_version", "_keys")

    def __init__(self, keys: Mapping[int, bytes], current_version: int) -> None:
        if current_version not in keys:
            raise ValueError("current key version is not in the key ring")
        ring: dict[int, bytes] = {}
        for version, key in keys.items():
            _check_version(version)
            if len(key) != KEY_SIZE:
                raise ValueError(f"key must be {KEY_SIZE} bytes")
            ring[version] = bytes(key)
        self._keys = ring
        self._ciphers = {
            version: AESGCM(derive_key(key, _SEAL_PURPOSE))
            for version, key in ring.items()
        }
        self._current_version = current_version

    def __repr__(self) -> str:
        return f"Sealer(current_version={self._current_version})"

    def master_key(self) -> bytes:
        """Return the current key. Pass it to `derive_key`; do not use it directly."""
        return self._keys[self._current_version]

    def seal(self, plaintext: bytes, *, aad: bytes) -> bytes:
        """Encrypt `plaintext` under the current key, bound to `aad` (not empty)."""
        _check_aad(aad)
        nonce = os.urandom(NONCE_SIZE)
        ciphertext = self._ciphers[self._current_version].encrypt(nonce, plaintext, aad)
        return bytes([self._current_version]) + nonce + ciphertext

    def open(self, blob: bytes, *, aad: bytes) -> bytes:
        """Decrypt a blob made by `seal`.

        Raise `ValueError` if `aad` is empty. Raise `DecryptionFailed` for any other
        problem.
        """
        _check_aad(aad)
        if len(blob) < 1 + NONCE_SIZE + TAG_SIZE:
            raise DecryptionFailed(_FAILED_MESSAGE) from None
        cipher = self._ciphers.get(blob[0])
        if cipher is None:
            raise DecryptionFailed(_FAILED_MESSAGE) from None
        nonce = blob[1 : 1 + NONCE_SIZE]
        try:
            return cipher.decrypt(nonce, blob[1 + NONCE_SIZE :], aad)
        except InvalidTag:
            raise DecryptionFailed(_FAILED_MESSAGE) from None


def sealer_from_secret(secret: SecretStr) -> Sealer:
    """Build a `Sealer` from the contents of the app key file."""
    keys, current_version = parse_key_ring(secret.get_secret_value())
    return Sealer(keys, current_version)
