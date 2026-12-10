"""Tests for field sealing (AES-GCM with versioned keys) and key derivation (HKDF)."""

import base64
import hashlib
import hmac
import os

import pytest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from kanakku.platform.security.crypto import (
    DecryptionFailed,
    Sealer,
    derive_key,
    parse_key_ring,
    sealer_from_secret,
)

KEY_1 = b"\x01" * 32
KEY_2 = b"\x02" * 32
AAD = b"owner-a/totp"
NONCE_SIZE = 12
TAG_SIZE = 16


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def ring_text(*entries: tuple[int, bytes]) -> str:
    return "\n".join(f"{version}:{b64(key)}" for version, key in entries) + "\n"


# --- Sealer ---


def test_seal_roundtrip():
    sealer = Sealer({1: KEY_1}, 1)
    blob = sealer.seal(b"JBSWY3DPEHPK3PXP", aad=AAD)
    assert sealer.open(blob, aad=AAD) == b"JBSWY3DPEHPK3PXP"


def test_seal_roundtrip_of_empty_plaintext():
    sealer = Sealer({1: KEY_1}, 1)
    assert sealer.open(sealer.seal(b"", aad=AAD), aad=AAD) == b""


def test_blob_layout_is_version_nonce_ciphertext_tag():
    sealer = Sealer({1: KEY_1, 7: KEY_2}, 7)
    blob = sealer.seal(b"hello", aad=AAD)
    assert blob[0] == 7
    assert len(blob) == 1 + NONCE_SIZE + len(b"hello") + TAG_SIZE


def test_nonces_and_blobs_are_unique_across_seals():
    sealer = Sealer({1: KEY_1}, 1)
    blobs = [sealer.seal(b"x", aad=AAD) for _ in range(500)]
    assert all(sealer.open(blob, aad=AAD) == b"x" for blob in blobs)
    assert len({blob[1 : 1 + NONCE_SIZE] for blob in blobs}) == len(blobs)
    assert len(set(blobs)) == len(blobs)


def test_blob_layout_known_answer():
    # Pins the format for every later task: version byte, 12-byte nonce, then
    # ciphertext and tag, sealed under the subkey HKDF(ring key, "seal"). A swap of
    # nonce and ciphertext, a different subkey, or the raw ring key all fail here.
    plaintext = b"known-answer plaintext"
    blob = Sealer({1: KEY_1}, 1).seal(plaintext, aad=AAD)
    assert blob[0] == 1
    nonce, ciphertext = blob[1 : 1 + NONCE_SIZE], blob[1 + NONCE_SIZE :]
    assert len(ciphertext) == len(plaintext) + TAG_SIZE
    assert (
        AESGCM(derive_key(KEY_1, b"seal")).decrypt(nonce, ciphertext, AAD) == plaintext
    )
    assert ciphertext[:-TAG_SIZE] != plaintext


def test_sealing_key_is_not_the_raw_ring_key():
    blob = Sealer({1: KEY_1}, 1).seal(b"secret", aad=AAD)
    nonce, ciphertext = blob[1 : 1 + NONCE_SIZE], blob[1 + NONCE_SIZE :]
    with pytest.raises(InvalidTag):
        AESGCM(KEY_1).decrypt(nonce, ciphertext, AAD)
    assert derive_key(KEY_1, b"seal") != KEY_1
    assert derive_key(KEY_1, b"seal") != derive_key(KEY_1, b"csrf")


def test_blob_known_answer_for_a_fixed_nonce(monkeypatch):
    # With the nonce fixed, the whole blob is deterministic and can be rebuilt here.
    fixed_nonce = bytes(range(NONCE_SIZE))
    monkeypatch.setattr(
        "kanakku.platform.security.crypto.os.urandom", lambda _n: fixed_nonce
    )
    blob = Sealer({3: KEY_1}, 3).seal(b"abc", aad=AAD)
    expected_ciphertext = AESGCM(derive_key(KEY_1, b"seal")).encrypt(
        fixed_nonce, b"abc", AAD
    )
    assert blob == bytes([3]) + fixed_nonce + expected_ciphertext


@pytest.mark.parametrize("aad", [b"", None])
def test_empty_aad_is_rejected_by_seal_and_open(aad):
    sealer = Sealer({1: KEY_1}, 1)
    blob = sealer.seal(b"secret", aad=AAD)
    with pytest.raises(ValueError, match="aad must not be empty"):
        sealer.seal(b"secret", aad=aad)
    with pytest.raises(ValueError, match="aad must not be empty"):
        sealer.open(blob, aad=aad)
    # The caller bug is loud even when the blob is also unusable.
    with pytest.raises(ValueError, match="aad must not be empty"):
        sealer.open(b"", aad=aad)


def test_nonces_do_not_repeat_across_sealer_instances():
    first, second = Sealer({1: KEY_1}, 1), Sealer({1: KEY_1}, 1)
    nonces_first = {first.seal(b"x", aad=AAD)[1 : 1 + NONCE_SIZE] for _ in range(200)}
    nonces_second = {second.seal(b"x", aad=AAD)[1 : 1 + NONCE_SIZE] for _ in range(200)}
    assert len(nonces_first) == 200
    assert len(nonces_second) == 200
    assert nonces_first.isdisjoint(nonces_second)


def test_wrong_aad_fails():
    sealer = Sealer({1: KEY_1}, 1)
    blob = sealer.seal(b"secret", aad=b"owner-a/totp")
    with pytest.raises(DecryptionFailed):
        sealer.open(blob, aad=b"owner-b/totp")


def test_tampered_blob_fails():
    sealer = Sealer({1: KEY_1}, 1)
    blob = sealer.seal(b"secret", aad=AAD)
    tampered = blob[:-1] + bytes([blob[-1] ^ 0x01])
    with pytest.raises(DecryptionFailed):
        sealer.open(tampered, aad=AAD)


@pytest.mark.parametrize("index", [1, 1 + NONCE_SIZE, 1 + NONCE_SIZE + 2])
def test_tampered_nonce_or_ciphertext_fails(index):
    sealer = Sealer({1: KEY_1}, 1)
    blob = bytearray(sealer.seal(b"secret", aad=AAD))
    blob[index] ^= 0x80
    with pytest.raises(DecryptionFailed):
        sealer.open(bytes(blob), aad=AAD)


def test_wrong_key_fails():
    blob = Sealer({1: KEY_1}, 1).seal(b"secret", aad=AAD)
    with pytest.raises(DecryptionFailed):
        Sealer({1: KEY_2}, 1).open(blob, aad=AAD)


def test_old_version_still_opens_after_rotation():
    old = Sealer({1: KEY_1}, 1)
    blob = old.seal(b"secret", aad=AAD)
    rotated = Sealer({1: KEY_1, 2: KEY_2}, 2)
    assert rotated.open(blob, aad=AAD) == b"secret"
    assert rotated.master_key() == KEY_2
    fresh = rotated.seal(b"secret", aad=AAD)
    assert fresh[0] == 2
    assert rotated.open(fresh, aad=AAD) == b"secret"
    with pytest.raises(DecryptionFailed):
        old.open(fresh, aad=AAD)


def test_unknown_version_fails():
    blob = Sealer({1: KEY_1, 2: KEY_2}, 2).seal(b"secret", aad=AAD)
    with pytest.raises(DecryptionFailed):
        Sealer({1: KEY_1}, 1).open(blob, aad=AAD)


def test_relabelled_version_byte_fails():
    blob = Sealer({1: KEY_1}, 1).seal(b"secret", aad=AAD)
    sealer = Sealer({1: KEY_1, 2: KEY_2}, 2)
    with pytest.raises(DecryptionFailed):
        sealer.open(bytes([2]) + blob[1:], aad=AAD)


@pytest.mark.parametrize(
    "length", [0, 1, 1 + NONCE_SIZE, 1 + NONCE_SIZE + TAG_SIZE - 1]
)
def test_truncated_blob_fails(length):
    sealer = Sealer({1: KEY_1}, 1)
    blob = sealer.seal(b"secret", aad=AAD)
    with pytest.raises(DecryptionFailed):
        sealer.open(blob[:length], aad=AAD)


def test_blob_cut_inside_the_ciphertext_fails():
    sealer = Sealer({1: KEY_1}, 1)
    blob = sealer.seal(b"a longer secret value", aad=AAD)
    with pytest.raises(DecryptionFailed):
        sealer.open(blob[:-3], aad=AAD)


def test_master_key_is_the_current_key():
    assert Sealer({1: KEY_1, 2: KEY_2}, 1).master_key() == KEY_1
    assert Sealer({1: KEY_1, 2: KEY_2}, 2).master_key() == KEY_2


def test_sealer_rejects_bad_construction():
    with pytest.raises(ValueError, match="current"):
        Sealer({1: KEY_1}, 2)
    with pytest.raises(ValueError, match="32 bytes"):
        Sealer({1: b"\x01" * 16}, 1)
    with pytest.raises(ValueError, match="version"):
        Sealer({256: KEY_1}, 256)
    with pytest.raises(ValueError, match="version"):
        Sealer({0: KEY_1}, 0)


def test_sealer_repr_hides_key_material():
    text = repr(Sealer({1: KEY_1}, 1))
    assert "current_version=1" in text
    assert repr(KEY_1) not in text
    assert KEY_1.hex() not in text


def test_failure_messages_carry_no_key_or_plaintext():
    plaintext = b"PLAINTEXT-CANARY-0123456789"
    sealer = Sealer({1: KEY_1}, 1)
    blob = sealer.seal(plaintext, aad=AAD)
    wrong_key = Sealer({1: KEY_2}, 1)
    cases = [
        (wrong_key, blob, AAD),
        (sealer, blob, b"other-aad"),
        (sealer, blob[:5], AAD),
        (sealer, bytes([9]) + blob[1:], AAD),
    ]
    for opener, candidate, aad in cases:
        with pytest.raises(DecryptionFailed) as caught:
            opener.open(candidate, aad=aad)
        for text in (str(caught.value), repr(caught.value)):
            assert "PLAINTEXT-CANARY" not in text
            assert KEY_1.hex() not in text
            assert KEY_2.hex() not in text
            assert b64(KEY_1) not in text
            assert b64(KEY_2) not in text
        assert caught.value.__cause__ is None
        assert caught.value.__suppress_context__


# --- parse_key_ring ---


def test_parse_key_ring_single_key():
    keys, current = parse_key_ring(ring_text((1, KEY_1)))
    assert keys == {1: KEY_1}
    assert current == 1


def test_parse_key_ring_current_is_the_highest_version_in_any_order():
    keys, current = parse_key_ring(ring_text((2, KEY_2), (1, KEY_1)))
    assert keys == {1: KEY_1, 2: KEY_2}
    assert current == 2


def test_parse_key_ring_ignores_blank_lines_and_surrounding_whitespace():
    text = f"\n  1:{b64(KEY_1)}  \r\n\r\n2:{b64(KEY_2)}\n\n"
    keys, current = parse_key_ring(text)
    assert keys == {1: KEY_1, 2: KEY_2}
    assert current == 2


@pytest.mark.parametrize("size", [0, 16, 31, 33, 64])
def test_parse_key_ring_rejects_wrong_key_length(size):
    with pytest.raises(ValueError, match="32 bytes"):
        parse_key_ring("1:" + b64(b"\x01" * size))


def test_parse_key_ring_rejects_short_key():
    with pytest.raises(ValueError, match="32 bytes"):
        parse_key_ring("1:" + b64(os.urandom(16)))


@pytest.mark.parametrize(
    "value",
    [
        "not base64 at all!",
        "AQEB*QEB",
        "AQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQE",  # missing padding
        "AQEB AQEB",
    ],
)
def test_parse_key_ring_rejects_bad_base64(value):
    with pytest.raises(ValueError, match="base64"):
        parse_key_ring(f"1:{value}")


def test_parse_key_ring_rejects_duplicate_versions():
    with pytest.raises(ValueError, match="duplicate"):
        parse_key_ring(ring_text((1, KEY_1), (1, KEY_2)))


@pytest.mark.parametrize("text", ["", "\n", "  \n \n"])
def test_parse_key_ring_rejects_empty_ring(text):
    with pytest.raises(ValueError, match="no keys"):
        parse_key_ring(text)


@pytest.mark.parametrize(
    "line",
    [
        b64(KEY_1),  # no version
        f":{b64(KEY_1)}",  # empty version
        f"x:{b64(KEY_1)}",
        f"-1:{b64(KEY_1)}",
        f"+1:{b64(KEY_1)}",
        f"1.5:{b64(KEY_1)}",
        f"0:{b64(KEY_1)}",
        f"256:{b64(KEY_1)}",
        f"٣:{b64(KEY_1)}",  # an Arabic-Indic digit
    ],
)
def test_parse_key_ring_rejects_bad_version(line):
    with pytest.raises(ValueError, match=r"version|separator"):
        parse_key_ring(line)


def test_parse_key_ring_accepts_the_version_range_ends():
    keys, current = parse_key_ring(ring_text((1, KEY_1), (255, KEY_2)))
    assert set(keys) == {1, 255}
    assert current == 255


def test_parse_key_ring_errors_name_the_line_and_never_the_key():
    secret_text = b64(b"\x07" * 16)
    text = f"1:{b64(KEY_1)}\n2:{secret_text}\n"
    with pytest.raises(ValueError, match="line 2") as caught:
        parse_key_ring(text)
    message = str(caught.value)
    assert secret_text not in message
    assert b64(KEY_1) not in message
    assert caught.value.__cause__ is None

    bad_base64 = "SECRETBASE64CANARY*"
    with pytest.raises(ValueError, match="line 1") as caught:
        parse_key_ring(f"1:{bad_base64}")
    assert "CANARY" not in str(caught.value)
    assert caught.value.__cause__ is None


# --- sealer_from_secret ---


def test_sealer_from_secret_roundtrip_and_rotation():
    old_blob = Sealer({1: KEY_1}, 1).seal(b"secret", aad=AAD)
    sealer = sealer_from_secret(SecretStr(ring_text((1, KEY_1), (2, KEY_2))))
    assert sealer.master_key() == KEY_2
    assert sealer.open(old_blob, aad=AAD) == b"secret"
    assert sealer.open(sealer.seal(b"new", aad=AAD), aad=AAD) == b"new"


def test_sealer_from_secret_rejects_a_bad_ring():
    with pytest.raises(ValueError, match="32 bytes"):
        sealer_from_secret(SecretStr("1:" + b64(b"short")))


# --- derive_key ---


def test_derive_key_is_deterministic_and_purpose_separated():
    master = KEY_1
    assert derive_key(master, b"csrf") == derive_key(master, b"csrf")
    assert derive_key(master, b"csrf") != derive_key(master, b"other")
    assert len(derive_key(master, b"csrf")) == 32


def test_derive_key_depends_on_the_master_key():
    assert derive_key(KEY_1, b"csrf") != derive_key(KEY_2, b"csrf")


def test_derive_key_is_not_the_master_key():
    assert derive_key(KEY_1, b"csrf") != KEY_1


def test_derive_key_matches_the_hkdf_sha256_definition():
    # RFC 5869 with no salt (a zero salt of hash length), SHA-256, 32 bytes,
    # info = b"kanakku/" + purpose. One expand block, so T(1) = HMAC(PRK, info || 0x01).
    prk = hmac.new(b"\x00" * 32, KEY_1, hashlib.sha256).digest()
    expected = hmac.new(prk, b"kanakku/csrf" + b"\x01", hashlib.sha256).digest()
    assert derive_key(KEY_1, b"csrf") == expected
