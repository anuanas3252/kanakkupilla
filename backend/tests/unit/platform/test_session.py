"""Session tokens and the checks `resolve_session` makes before it touches the database.

The database half of `resolve_session` is tested in
`tests/integration/platform/test_gate.py`.
"""

import base64
import hashlib
from datetime import UTC, datetime, timedelta

import pytest

from kanakku.platform.db.uow import UnitOfWork
from kanakku.platform.security.principal import Principal
from kanakku.platform.security.session import (
    SESSION_COOKIE,
    hash_session_token,
    is_session_token,
    new_session_token,
    resolve_session,
)

NOW = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
IDLE = timedelta(minutes=30)
# A token-shaped value (43 characters of base64url), built at run time so that no
# secret-like literal sits in the source.
VALID = base64.urlsafe_b64encode(bytes(range(32))).rstrip(b"=").decode("ascii")

MALFORMED = {
    "empty": "",
    "short": VALID[:-1],
    "long": VALID + "A",
    "oversized": "A" * 4096,
    "padded": VALID[:-1] + "=",
    "standard_base64": VALID[:-1] + "+",
    "slash": VALID[:-1] + "/",
    "dot": VALID[:-1] + ".",
    "space": VALID[:-1] + " ",
    "newline": VALID[:-1] + "\n",
    "nul": VALID[:-1] + "\x00",
    "non_ascii": VALID[:-1] + "é",
    "fullwidth_digit": VALID[:-1] + "\uff11",
    "surrogate": VALID[:-1] + "\ud800",
}


def no_database(principal: Principal | None) -> UnitOfWork:
    pytest.fail("resolve_session opened a unit of work for a malformed token")


def test_session_cookie_name_has_the_host_prefix():
    assert SESSION_COOKIE == "__Host-kp_session"


def test_new_session_token_is_256_bits_of_base64url():
    tokens = {new_session_token() for _ in range(64)}
    assert len(tokens) == 64
    for token in tokens:
        assert is_session_token(token)
        assert len(token) == 43


def test_hash_session_token_is_sha256_of_the_token():
    assert hash_session_token(VALID) == hashlib.sha256(VALID.encode("ascii")).digest()
    assert len(hash_session_token(VALID)) == 32


@pytest.mark.parametrize("token", MALFORMED.values(), ids=MALFORMED)
def test_malformed_tokens_are_not_session_tokens(token):
    assert not is_session_token(token)


@pytest.mark.parametrize("token", MALFORMED.values(), ids=MALFORMED)
def test_hash_session_token_refuses_malformed_tokens_without_quoting_them(token):
    with pytest.raises(ValueError, match=r"^not a session token$"):
        hash_session_token(token)


@pytest.mark.parametrize("token", MALFORMED.values(), ids=MALFORMED)
def test_resolve_session_refuses_malformed_tokens_before_the_database(token):
    assert resolve_session(no_database, token, now=NOW, idle=IDLE) is None


@pytest.mark.parametrize("token", [None, b"x" * 43, 43], ids=["none", "bytes", "int"])
def test_resolve_session_refuses_non_text_tokens_before_the_database(token):
    assert resolve_session(no_database, token, now=NOW, idle=IDLE) is None


def test_resolve_session_needs_an_aware_time():
    with pytest.raises(ValueError, match="now must be timezone-aware"):
        resolve_session(no_database, VALID, now=NOW.replace(tzinfo=None), idle=IDLE)


@pytest.mark.parametrize(
    "idle", [timedelta(0), timedelta(seconds=-1), timedelta(microseconds=999_999)]
)
def test_resolve_session_needs_an_idle_time_of_at_least_a_second(idle):
    with pytest.raises(ValueError, match="idle must be at least one second"):
        resolve_session(no_database, VALID, now=NOW, idle=idle)
