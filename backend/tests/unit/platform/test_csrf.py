"""The CSRF synchronizer token (ARCHITECTURE 11.2, SR-05, SR-12).

The token is `base64url(HMAC-SHA256(derive_key(app_key, b"csrf"), session_token))`
without padding (Global Constraints).
"""

import base64
import hashlib
import hmac

import pytest

from kanakku.platform.security.crypto import derive_key
from kanakku.platform.security.csrf import (
    CSRF_HEADER,
    csrf_matches,
    csrf_token_for,
    derive_csrf_key,
)

MASTER = b"\x01" * 32
K = derive_key(MASTER, b"csrf")
OTHER_KEY = derive_key(MASTER, b"seal")
# A token-shaped value (43 characters of base64url), built at run time so that no
# secret-like literal sits in the source.
SESSION_TOKEN = base64.urlsafe_b64encode(bytes(range(32))).rstrip(b"=").decode("ascii")
BASE64URL_43 = r"[A-Za-z0-9_-]{43}"


def expected_token(session_token: str, key: bytes) -> str:
    mac = hmac.new(key, session_token.encode("ascii"), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode("ascii")


def test_csrf_header_name():
    assert CSRF_HEADER == "X-CSRF-Token"


def test_csrf_token_is_bound_to_session_and_key():
    assert (
        csrf_token_for("tok-a", K)
        == csrf_token_for("tok-a", K)
        != csrf_token_for("tok-b", K)
    )
    assert csrf_token_for("tok-a", K) != csrf_token_for("tok-a", OTHER_KEY)
    assert not csrf_matches("tok-a", None, K) and not csrf_matches("tok-a", "", K)


def test_csrf_token_is_unpadded_base64url_hmac_sha256():
    token = csrf_token_for(SESSION_TOKEN, K)
    assert token == expected_token(SESSION_TOKEN, K)
    # 32 bytes of HMAC-SHA256 give 43 characters without padding.
    assert len(token) == 43
    assert "=" not in token
    assert set(token) <= set(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    )


def test_csrf_key_is_derived_for_its_own_purpose():
    assert derive_csrf_key(MASTER) == derive_key(MASTER, b"csrf")
    assert derive_csrf_key(MASTER) != derive_key(MASTER, b"seal")
    assert derive_csrf_key(MASTER) != MASTER


def test_csrf_matches_the_token_of_its_own_session_only():
    token = csrf_token_for(SESSION_TOKEN, K)
    assert csrf_matches(SESSION_TOKEN, token, K)
    assert not csrf_matches("another-session-token", token, K)
    assert not csrf_matches(SESSION_TOKEN, token, OTHER_KEY)


@pytest.mark.parametrize(
    "presented",
    [
        "x",
        "padded=",
        " leading-space",
        "é" * 43,
        "\x00" * 43,
        "\ud800" * 43,  # a lone surrogate cannot be encoded as UTF-8 strictly
        "A" * 10_000,
    ],
    ids=[
        "short",
        "padded",
        "space",
        "non-ascii",
        "nul",
        "surrogate",
        "oversized",
    ],
)
def test_csrf_matches_refuses_malformed_values_without_raising(presented):
    assert not csrf_matches(SESSION_TOKEN, presented, K)


@pytest.mark.parametrize("change", ["pad", "truncate", "case", "whitespace"])
def test_csrf_matches_refuses_near_misses(change):
    token = csrf_token_for(SESSION_TOKEN, K)
    near_miss = {
        "pad": token + "=",
        "truncate": token[:-1],
        "case": token.swapcase(),
        "whitespace": f" {token}",
    }[change]
    assert near_miss != token
    assert not csrf_matches(SESSION_TOKEN, near_miss, K)


def test_csrf_matches_compares_in_constant_time(monkeypatch):
    calls: list[tuple[object, object]] = []
    real_compare = hmac.compare_digest

    def spy(a: bytes, b: bytes) -> bool:
        calls.append((a, b))
        return real_compare(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)
    token = csrf_token_for(SESSION_TOKEN, K)
    assert csrf_matches(SESSION_TOKEN, token, K)
    assert not csrf_matches(SESSION_TOKEN, "wrong", K)
    assert len(calls) == 2


@pytest.mark.parametrize("key", [b"", b"\x01" * 31])
def test_csrf_refuses_a_short_key(key):
    with pytest.raises(ValueError, match="csrf key must be at least 32 bytes"):
        csrf_token_for(SESSION_TOKEN, key)
    with pytest.raises(ValueError, match="csrf key must be at least 32 bytes"):
        csrf_matches(SESSION_TOKEN, "anything", key)
