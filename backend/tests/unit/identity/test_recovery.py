import re

import argon2
import pytest

from kanakku.modules.identity.domain.passwords import DUMMY_HASH
from kanakku.modules.identity.domain.recovery import (
    RECOVERY_CODE_COUNT,
    hash_recovery_code,
    match_recovery_code,
    new_recovery_codes,
    normalize_recovery_code,
    verify_recovery_code,
)

CODE_PATTERN = r"[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}"


@pytest.fixture(scope="module")
def stored() -> str:
    return hash_recovery_code("abcd-efgh-ijkl")


def test_recovery_codes_format_and_uniqueness():
    codes = new_recovery_codes()
    assert len(set(codes)) == 10 and all(
        re.fullmatch(r"[a-z2-7]{4}-[a-z2-7]{4}-[a-z2-7]{4}", c) for c in codes
    )
    assert normalize_recovery_code(" ABCD EFGH-ijkl ") == "abcd-efgh-ijkl"


def test_the_default_count_is_ten():
    assert RECOVERY_CODE_COUNT == 10
    assert len(new_recovery_codes()) == RECOVERY_CODE_COUNT


def test_the_count_can_be_set():
    assert len(new_recovery_codes(3)) == 3


def test_two_batches_share_no_code():
    assert not set(new_recovery_codes()) & set(new_recovery_codes())


@pytest.mark.parametrize(
    "raw",
    [
        "abcd-efgh-ijkl",
        "ABCD-EFGH-IJKL",
        " abcd efgh ijkl ",
        "abcdefghijkl",
        "abcd--efgh  ijkl",
        "abcd\tefgh\nijkl",
        "ab cd ef gh ij kl",
        "\uff41\uff42\uff43\uff44-\uff45\uff46\uff47\uff48-\uff49\uff4a\uff4b\uff4c",
    ],
)
def test_normalize_recovery_code_reaches_the_canonical_form(raw):
    assert normalize_recovery_code(raw) == "abcd-efgh-ijkl"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("zzz", "zzz"),
        ("ABCD-EFGH", "abcdefgh"),
        ("abcd-efgh-ijkl-m", "abcdefghijklm"),
    ],
)
def test_normalize_recovery_code_leaves_a_wrong_length_ungrouped(raw, expected):
    # No separators are added, so the result can never match a stored code.
    assert normalize_recovery_code(raw) == expected


def test_hash_is_argon2id_and_salted(stored):
    assert stored.startswith("$argon2id$")
    assert hash_recovery_code("abcd-efgh-ijkl") != stored


def test_every_new_code_verifies_against_its_own_hash_only():
    first, second = new_recovery_codes(2)
    hashed = hash_recovery_code(first)
    assert verify_recovery_code(hashed, first) is True
    assert verify_recovery_code(hashed, second) is False


@pytest.mark.parametrize(
    "typed",
    ["abcd-efgh-ijkl", "ABCD-EFGH-IJKL", "abcd efgh ijkl", " abcdefghijkl "],
)
def test_verify_accepts_any_spelling_of_the_code(stored, typed):
    assert verify_recovery_code(stored, typed) is True


def test_a_code_is_hashed_in_its_canonical_form():
    assert verify_recovery_code(hash_recovery_code("ABCD EFGH IJKL"), "abcd-efgh-ijkl")


@pytest.mark.parametrize(
    "typed",
    [
        "abcd-efgh-ijkm",
        "",
        "abcd-efgh",
        "abcd-efgh-ijkl-mnop",
        "abcd-efgh-ij!1",
        "x" * 10_000,
    ],
)
def test_verify_rejects_wrong_or_malformed_codes(stored, typed):
    assert verify_recovery_code(stored, typed) is False


@pytest.mark.parametrize(
    "bad_hash",
    [
        "",
        "not-a-hash",
        "$argon2id$v=19$garbage",
        "\u00e9",
        "$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHQ$\u00e9\u00e9\u00e9",
        "\ud800",
    ],
)
def test_verify_returns_false_for_an_invalid_hash(bad_hash):
    assert verify_recovery_code(bad_hash, "abcd-efgh-ijkl") is False


def test_verify_returns_false_for_a_stored_hash_with_a_non_ascii_character(stored):
    # argon2-cffi encodes the hash as ASCII outside the errors it documents.
    assert verify_recovery_code(stored[:-1] + "\u00e9", "abcd-efgh-ijkl") is False


def test_malformed_codes_never_reach_argon2(monkeypatch, stored):
    calls = []
    real_verify = argon2.PasswordHasher.verify

    def spy(self, hash, password):
        calls.append(password)
        return real_verify(self, hash, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", spy)

    assert verify_recovery_code(stored, "x" * 10_000) is False
    assert verify_recovery_code(stored, "abcd-efgh") is False
    assert verify_recovery_code(stored, "abcd-efgh-ij!1") is False
    assert calls == []

    # The control: a well-formed code does reach Argon2.
    assert verify_recovery_code(stored, "abcd-efgh-ijkl") is True
    assert len(calls) == 1


def test_generated_codes_match_the_stored_format():
    assert all(re.fullmatch(CODE_PATTERN, c) for c in new_recovery_codes(25))


# --- match_recovery_code --------------------------------------------------------------


@pytest.fixture(scope="module")
def three_codes() -> list[tuple[str, str, str]]:
    """Three (key, code, hash) triples. Hashing is slow, so the module shares them."""
    codes = new_recovery_codes(3)
    return [(f"id-{i}", code, hash_recovery_code(code)) for i, code in enumerate(codes)]


@pytest.fixture
def argon2_calls(monkeypatch) -> list[str]:
    """Every hash that Argon2 verifies against, in order."""
    calls: list[str] = []
    real_verify = argon2.PasswordHasher.verify

    def spy(self, hash, password):
        calls.append(hash)
        return real_verify(self, hash, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", spy)
    return calls


def candidates_of(three_codes) -> list[tuple[str, str]]:
    return [(key, stored) for key, _, stored in three_codes]


def test_match_recovery_code_returns_the_key_of_the_matching_hash(three_codes):
    candidates = candidates_of(three_codes)
    for key, code, _ in three_codes:
        assert match_recovery_code(candidates, code) == key
        assert match_recovery_code(candidates, code.upper().replace("-", " ")) == key


def test_match_recovery_code_returns_none_for_a_wrong_or_malformed_code(three_codes):
    candidates = candidates_of(three_codes)
    assert match_recovery_code(candidates, new_recovery_codes(1)[0]) is None
    assert match_recovery_code(candidates, "not a code") is None
    assert match_recovery_code([], three_codes[0][1]) is None


def test_match_recovery_code_does_the_same_work_whatever_matches(
    three_codes, argon2_calls
):
    # Every candidate is verified, the list is padded with DUMMY_HASH up to
    # RECOVERY_CODE_COUNT, and the loop never stops at a match. So the work shows
    # neither which code matched, nor how many codes are left, nor whether the caller
    # had any candidates at all (sign-in passes none when the password is wrong).
    candidates = candidates_of(three_codes)
    stored_hashes = [stored for _, _, stored in three_codes]
    padding = [DUMMY_HASH] * (RECOVERY_CODE_COUNT - len(candidates))

    assert match_recovery_code(candidates, three_codes[0][1]) == "id-0"
    assert argon2_calls == [*stored_hashes, *padding]

    argon2_calls.clear()
    assert match_recovery_code(candidates, new_recovery_codes(1)[0]) is None
    assert argon2_calls == [*stored_hashes, *padding]

    argon2_calls.clear()
    assert match_recovery_code([], three_codes[0][1]) is None
    assert argon2_calls == [DUMMY_HASH] * RECOVERY_CODE_COUNT


def test_match_recovery_code_verifies_every_candidate_beyond_the_count(argon2_calls):
    code = new_recovery_codes(1)[0]
    # DUMMY_HASH is a valid hash of nothing anybody holds, so no code matches it.
    candidates = [(index, DUMMY_HASH) for index in range(RECOVERY_CODE_COUNT + 1)]
    assert match_recovery_code(candidates, code) is None
    assert len(argon2_calls) == RECOVERY_CODE_COUNT + 1


def test_match_recovery_code_spends_no_argon2_on_a_malformed_code(
    three_codes, argon2_calls
):
    assert match_recovery_code(candidates_of(three_codes), "x" * 32) is None
    assert argon2_calls == []
