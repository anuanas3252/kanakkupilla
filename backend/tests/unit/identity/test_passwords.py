import argon2
import pytest
from argon2.exceptions import VerifyMismatchError

from kanakku.kernel.errors import ValidationFailed
from kanakku.modules.identity.domain.passwords import (
    DUMMY_HASH,
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    hash_password,
    normalize_password,
    validate_new_password,
    validate_password_length,
    verify_password,
)

LIGATURE = "\ufb01"  # LATIN SMALL LIGATURE FI, which NFKC expands to "fi"


@pytest.fixture(scope="module")
def stored() -> str:
    # One Argon2 hash is shared by the tests that only need a valid stored hash.
    return hash_password("correct horse battery")


def test_length_limits_are_twelve_to_1024():
    assert MIN_PASSWORD_LENGTH == 12
    assert MAX_PASSWORD_LENGTH == 1024


def test_password_length_bounds():
    with pytest.raises(ValidationFailed) as e:
        validate_new_password("x" * 11)
    assert e.value.errors[0].code == "too_short"
    validate_new_password("x" * 12)
    with pytest.raises(ValidationFailed):
        validate_new_password("x" * 1025)


def test_password_limits_are_inclusive():
    validate_new_password("x" * MIN_PASSWORD_LENGTH)
    validate_new_password("x" * MAX_PASSWORD_LENGTH)


def test_too_long_has_its_own_code_and_field():
    with pytest.raises(ValidationFailed) as e:
        validate_new_password("x" * 1025, field="password")
    [error] = e.value.errors
    assert error.code == "too_long"
    assert error.loc == ("password",)


def test_validate_password_length_refuses_only_the_upper_limit():
    # Sign-in checks the upper limit before Argon2. A short password is just wrong.
    validate_password_length("")
    validate_password_length("x")
    validate_password_length("x" * MAX_PASSWORD_LENGTH)
    with pytest.raises(ValidationFailed) as e:
        validate_password_length("x" * (MAX_PASSWORD_LENGTH + 1))
    [error] = e.value.errors
    assert (error.loc, error.code) == (("password",), "too_long")


def test_validate_password_length_counts_after_nfkc_and_names_the_field():
    # U+FDFA expands to 18 characters under NFKC: 57 of them are 1,026.
    with pytest.raises(ValidationFailed) as e:
        validate_password_length("\ufdfa" * 57, field="current")
    assert e.value.errors[0].loc == ("current",)
    validate_password_length("e\u0301" * 1000)  # composes to 1,000


def test_validate_password_length_never_echoes_the_password():
    secret = "q" * 1020 + "LEAK1"
    with pytest.raises(ValidationFailed) as e:
        validate_password_length(secret)
    for text in (str(e.value), repr(e.value), e.value.errors[0].message):
        assert "LEAK1" not in text


def test_validate_new_password_and_sign_in_share_the_too_long_error():
    with pytest.raises(ValidationFailed) as new:
        validate_new_password("x" * 1025, field="password")
    with pytest.raises(ValidationFailed) as sign_in:
        validate_password_length("x" * 1025, field="password")
    assert new.value.errors == sign_in.value.errors


def test_too_short_defaults_to_the_new_password_field():
    with pytest.raises(ValidationFailed) as e:
        validate_new_password("x" * 11)
    assert e.value.errors[0].loc == ("new_password",)


def test_length_is_counted_after_nfkc():
    validate_new_password(LIGATURE * 6)  # 6 characters become 12
    with pytest.raises(ValidationFailed) as short:
        validate_new_password(LIGATURE * 5)  # 5 characters become 10
    assert short.value.errors[0].code == "too_short"
    with pytest.raises(ValidationFailed) as long:
        validate_new_password(LIGATURE * 513)  # 513 characters become 1,026
    assert long.value.errors[0].code == "too_long"
    validate_new_password("e\u0301" * 600)  # 1,200 characters compose to 600


def test_validation_errors_never_echo_the_password():
    secret = "sh0rt-pw!!!"
    assert len(secret) == 11
    with pytest.raises(ValidationFailed) as e:
        validate_new_password(secret)
    for text in (e.value.errors[0].message, str(e.value), repr(e.value)):
        assert secret not in text


def test_a_password_that_cannot_be_encoded_is_rejected():
    with pytest.raises(ValidationFailed) as e:
        validate_new_password("\ud800" * 12)
    assert e.value.errors[0].code == "invalid_characters"


def test_normalize_password_is_nfkc():
    assert normalize_password(LIGATURE + "sh") == "fish"
    assert normalize_password("e\u0301") == "\u00e9"
    assert normalize_password("plain") == "plain"


def test_password_nfkc_ligature_verifies_plain_form():
    assert verify_password(hash_password("\ufb01sh-password-1"), "fish-password-1")


def test_composed_and_decomposed_forms_verify_each_other():
    assert verify_password(hash_password("caf\u00e9-password"), "cafe\u0301-password")


def test_hash_is_argon2id_with_the_library_defaults(stored):
    assert stored.startswith("$argon2id$")
    defaults = argon2.PasswordHasher()
    assert argon2.extract_parameters(stored) == argon2.Parameters(
        type=argon2.Type.ID,
        version=19,
        salt_len=defaults.salt_len,
        hash_len=defaults.hash_len,
        time_cost=defaults.time_cost,
        memory_cost=defaults.memory_cost,
        parallelism=defaults.parallelism,
    )


def test_the_hash_cost_never_drops_below_the_floor(stored):
    # The test above follows the library defaults, so a release that lowers them
    # would pass it. This floor does not move: Argon2id, 64 MiB, three passes.
    for value in (stored, DUMMY_HASH):
        parameters = argon2.extract_parameters(value)
        assert parameters.type is argon2.Type.ID
        assert parameters.memory_cost >= 65536
        assert parameters.time_cost >= 3


def test_hashes_of_one_password_differ_by_salt(stored):
    assert hash_password("correct horse battery") != stored


def test_verify_accepts_the_right_password_and_rejects_others(stored):
    assert verify_password(stored, "correct horse battery") is True
    assert verify_password(stored, "correct horse batterY") is False
    assert verify_password(stored, "") is False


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
    assert verify_password(bad_hash, "correct horse battery") is False


def test_verify_returns_false_for_a_stored_hash_with_a_non_ascii_character(stored):
    # argon2-cffi encodes the hash as ASCII outside the errors it documents.
    assert verify_password(stored[:-1] + "\u00e9", "correct horse battery") is False
    assert verify_password(DUMMY_HASH[:-1] + "\u00e9", "correct horse battery") is False


def test_verify_returns_false_for_a_truncated_hash(stored):
    assert verify_password(stored[:-8], "correct horse battery") is False


def test_verify_accepts_the_longest_password():
    longest = "y" * MAX_PASSWORD_LENGTH
    assert verify_password(hash_password(longest), longest) is True


def test_verify_returns_false_for_a_password_that_cannot_be_encoded(stored):
    assert verify_password(stored, "\ud800" * 12) is False


def test_verify_rejects_oversized_input_fast():
    assert verify_password(hash_password("x" * 12), "x" * 1025) is False


def test_verify_rejects_oversized_input_without_calling_argon2(monkeypatch, stored):
    calls = []
    real_verify = argon2.PasswordHasher.verify

    def spy(self, hash, password):
        calls.append(password)
        return real_verify(self, hash, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", spy)

    assert verify_password(stored, "x" * 1025) is False
    assert calls == []

    # The control: input within the limit does reach Argon2, so the spy can see calls.
    assert verify_password(stored, "correct horse battery") is True
    assert len(calls) == 1


def test_oversized_check_uses_the_length_after_nfkc(stored):
    # 1,200 characters that compose to 600 are within the limit, so Argon2 runs.
    long_but_composable = "e\u0301" * 600
    assert verify_password(hash_password(long_but_composable), long_but_composable)
    assert verify_password(stored, "e\u0301" * 600) is False


def test_dummy_hash_is_a_valid_argon2id_hash_that_never_matches(stored):
    assert DUMMY_HASH.startswith("$argon2id$")
    # It has the cost of a real hash, so verifying against it takes the same time.
    assert argon2.extract_parameters(DUMMY_HASH) == argon2.extract_parameters(stored)
    with pytest.raises(VerifyMismatchError):
        argon2.PasswordHasher().verify(DUMMY_HASH, "correct horse battery")
    assert verify_password(DUMMY_HASH, "correct horse battery") is False
