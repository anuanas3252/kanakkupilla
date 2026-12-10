import base64
import hmac
import re
from datetime import UTC, datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import pyotp
import pytest

from kanakku.modules.identity.domain.totp import (
    TOTP_ENROLMENT_TTL,
    TOTP_ISSUER,
    match_totp_step,
    new_totp_secret,
    provisioning_uri,
    totp_aad,
    totp_enrolment_aad,
)

# The RFC 6238 Appendix B secret, the ASCII string 12345678901234567890 in base32.
RFC_SECRET = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"

# RFC 4226 Appendix D: the 6-digit code for counters 0 to 4. A TOTP step is the counter.
STEP_CODES = {0: "755224", 1: "287082", 2: "359152", 3: "969429", 4: "338314"}


def at(s: float) -> datetime:
    return datetime.fromtimestamp(s, UTC)


def test_totp_aad_binds_the_secret_to_the_owner():
    # The stored form is part of the schema, so the bytes are pinned, not recomputed.
    owner_id = UUID("01900000-0000-7000-8000-00000000000a")
    assert totp_aad(owner_id) == owner_id.bytes + b"/totp"
    assert totp_aad(owner_id) != totp_aad(UUID("01900000-0000-7000-8000-00000000000b"))


def test_totp_enrolment_aad_binds_a_pending_secret_to_its_owner_and_enrolment():
    # Pinned bytes, as for `totp_aad`: a pending secret is sealed with this AAD, so
    # it can never be opened as the owner's active secret or as another enrolment's.
    owner_id = UUID("01900000-0000-7000-8000-00000000000a")
    enrolment_id = UUID("01900000-0000-7000-8000-0000000000e1")
    aad = totp_enrolment_aad(owner_id, enrolment_id)
    assert aad == owner_id.bytes + b"/totp-enrolment/" + enrolment_id.bytes
    others = {
        totp_aad(owner_id),
        totp_enrolment_aad(owner_id, UUID("01900000-0000-7000-8000-0000000000e2")),
        totp_enrolment_aad(UUID("01900000-0000-7000-8000-00000000000b"), enrolment_id),
    }
    assert aad not in others


def test_a_totp_enrolment_lasts_ten_minutes():
    assert timedelta(minutes=10) == TOTP_ENROLMENT_TTL


def test_issuer_is_kanakkupilla():
    assert TOTP_ISSUER == "Kanakkupilla"


def test_totp_matches_rfc_vectors():
    assert match_totp_step(RFC_SECRET, "287082", now=at(59), last_used_step=None) == 1
    assert (
        match_totp_step(RFC_SECRET, "081804", now=at(1111111109), last_used_step=None)
        == 37037036
    )
    assert (
        match_totp_step(RFC_SECRET, "005924", now=at(1234567890), last_used_step=None)
        == 41152263
    )


@pytest.mark.parametrize(
    ("seconds", "code", "step"),
    [
        (1111111111, "050471", 37037037),
        (2000000000, "279037", 66666666),
        (20000000000, "353130", 666666666),
    ],
)
def test_totp_matches_more_rfc_vectors(seconds, code, step):
    # RFC 6238 Appendix B, SHA-1, the last six of the eight digits.
    assert match_totp_step(RFC_SECRET, code, now=at(seconds), last_used_step=None) == (
        step
    )


def test_totp_rejects_replay_and_old_steps():
    assert match_totp_step(RFC_SECRET, "287082", now=at(59), last_used_step=1) is None
    assert (
        match_totp_step(RFC_SECRET, "287082", now=at(89), last_used_step=0) == 1
    )  # one step back is allowed
    assert (
        match_totp_step(RFC_SECRET, "287082", now=at(119), last_used_step=0) is None
    )  # two steps back
    assert (
        match_totp_step(RFC_SECRET, "28708a", now=at(59), last_used_step=None) is None
    )


@pytest.mark.parametrize(
    ("seconds", "step_of_code", "accepted"),
    [
        (59, 0, True),  # now is step 1: one step back
        (59, 1, True),  # the current step
        (59, 2, True),  # one step ahead
        (59, 3, False),  # two steps ahead
        (89, 0, False),  # now is step 2: two steps back
        (89, 1, True),
        (89, 3, True),
        (89, 4, False),
        (60, 0, False),  # the step turns over at exactly 60 s
        (60, 1, True),
    ],
)
def test_totp_accepts_exactly_one_step_either_side(seconds, step_of_code, accepted):
    result = match_totp_step(
        RFC_SECRET, STEP_CODES[step_of_code], now=at(seconds), last_used_step=None
    )
    assert result == (step_of_code if accepted else None)


def test_a_replayed_step_fails_even_inside_the_window():
    now = at(89)  # step 2, so steps 1, 2 and 3 are in the window
    assert match_totp_step(RFC_SECRET, STEP_CODES[2], now=now, last_used_step=1) == 2
    assert match_totp_step(RFC_SECRET, STEP_CODES[2], now=now, last_used_step=2) is None
    # A step older than the last used one fails too, so a used code cannot come back.
    assert match_totp_step(RFC_SECRET, STEP_CODES[1], now=now, last_used_step=2) is None
    assert match_totp_step(RFC_SECRET, STEP_CODES[3], now=now, last_used_step=2) == 3


def test_a_step_equal_to_the_last_used_step_is_rejected_but_the_next_is_not():
    now = at(59)
    assert match_totp_step(RFC_SECRET, STEP_CODES[0], now=now, last_used_step=0) is None
    assert match_totp_step(RFC_SECRET, STEP_CODES[1], now=now, last_used_step=0) == 1


def test_the_result_is_an_int_step_and_not_a_bool():
    result = match_totp_step(RFC_SECRET, "755224", now=at(59), last_used_step=None)
    assert result == 0
    assert type(result) is int


@pytest.mark.parametrize(
    "bad_code",
    [
        "",
        "28708",
        "2870822",
        "28708a",
        " 287082",
        "287082 ",
        "287 082",
        "-87082",
        "\uff12\uff18\uff17\uff10\uff18\uff12",  # fullwidth digits are str.isdigit()
        "\u00b2\u2078\u2077\u2070\u2078\u00b2",  # superscript digits
        "\ud800" * 6,
    ],
)
def test_malformed_codes_fail_without_raising(bad_code):
    assert (
        match_totp_step(RFC_SECRET, bad_code, now=at(59), last_used_step=None) is None
    )


def test_a_code_for_another_secret_fails():
    other = new_totp_secret()
    assert match_totp_step(other, "287082", now=at(59), last_used_step=None) is None


def test_comparison_uses_hmac_compare_digest(monkeypatch):
    calls = []
    real = hmac.compare_digest

    def spy(a, b):
        calls.append((a, b))
        return real(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)

    assert match_totp_step(RFC_SECRET, "287082", now=at(59), last_used_step=None) == 1
    # Steps 0, 1 and 2, each compared once with the typed code, in that order.
    assert calls == [
        (STEP_CODES[0], "287082"),
        (STEP_CODES[1], "287082"),
        (STEP_CODES[2], "287082"),
    ]


@pytest.mark.parametrize(
    ("typed_step", "last_used_step", "comparisons"),
    [
        (0, None, 3),  # a match on the first candidate does not end the loop
        (1, None, 3),
        (2, None, 3),
        (3, None, 3),  # no match: still three
        (1, 0, 2),  # step 0 is skipped as used, so only steps 1 and 2 are compared
        (2, 1, 1),
        (2, 2, 0),
    ],
)
def test_every_unused_candidate_is_compared_whatever_matches(
    monkeypatch, typed_step, last_used_step, comparisons
):
    calls = []
    real = hmac.compare_digest

    def spy(a, b):
        calls.append(a)
        return real(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)

    match_totp_step(
        RFC_SECRET,
        STEP_CODES[typed_step],
        now=at(59),
        last_used_step=last_used_step,
    )
    assert len(calls) == comparisons


def test_when_two_steps_give_the_same_code_the_later_step_wins():
    low, high, code = 910_737, 910_738, "911617"
    verifier = pyotp.TOTP(RFC_SECRET)
    # The setup is real: the RFC secret gives one code for both adjacent steps.
    assert verifier.at(low * 30) == verifier.at(high * 30) == code

    in_low = at(low * 30 + 5)  # the window is low - 1, low, high
    assert match_totp_step(RFC_SECRET, code, now=in_low, last_used_step=None) == high
    # Recording the returned step blocks the code everywhere in the window.
    assert match_totp_step(RFC_SECRET, code, now=in_low, last_used_step=high) is None
    # With only the lower step used, the later one is still fresh.
    assert match_totp_step(RFC_SECRET, code, now=in_low, last_used_step=low) == high

    in_high = at(high * 30 + 5)  # the window is low, high, high + 1
    assert match_totp_step(RFC_SECRET, code, now=in_high, last_used_step=None) == high
    assert match_totp_step(RFC_SECRET, code, now=in_high, last_used_step=high) is None


def test_the_time_may_carry_any_utc_offset():
    plus_five_thirty = at(59).astimezone(timezone(timedelta(hours=5, minutes=30)))
    result = match_totp_step(
        RFC_SECRET, "287082", now=plus_five_thirty, last_used_step=None
    )
    assert result == 1


def test_a_naive_time_is_refused():
    with pytest.raises(ValueError, match="timezone-aware"):
        match_totp_step(
            RFC_SECRET,
            "287082",
            now=datetime(1970, 1, 1, 0, 0, 59),
            last_used_step=None,
        )


def test_new_secret_is_160_bits_of_base32_and_unique():
    secret = new_totp_secret()
    assert re.fullmatch(r"[A-Z2-7]{32}", secret)
    assert len(base64.b32decode(secret)) == 20
    assert new_totp_secret() != secret


def test_provisioning_uri_carries_issuer_login_and_secret():
    secret = new_totp_secret()
    uri = provisioning_uri(secret, "owner")
    parts = urlsplit(uri)
    query = parse_qs(parts.query)
    assert parts.scheme == "otpauth"
    assert parts.netloc == "totp"
    assert parts.path == "/Kanakkupilla:owner"
    assert query["secret"] == [secret]
    assert query["issuer"] == ["Kanakkupilla"]


def test_provisioning_uri_keeps_dots_and_hyphens_in_the_login():
    uri = provisioning_uri(RFC_SECRET, "my.login-1")
    assert urlsplit(uri).path == "/Kanakkupilla:my.login-1"
    assert RFC_SECRET in uri
