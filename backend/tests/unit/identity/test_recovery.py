import re

import argon2
import pytest

from kanakku.modules.identity.domain.recovery import (
    RECOVERY_CODE_COUNT,
    hash_recovery_code,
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
