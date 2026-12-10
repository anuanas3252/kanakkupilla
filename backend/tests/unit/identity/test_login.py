import hashlib

import pytest

from kanakku.kernel.errors import ValidationFailed
from kanakku.modules.identity.domain.login import (
    fold_login,
    is_valid_login,
    login_fingerprint,
    normalize_login,
)


def test_normalize_login_case_space_and_width():
    assert normalize_login(" Owner ") == "owner"
    assert normalize_login("\uff4f\uff57\uff4e\uff45\uff52") == "owner"  # fullwidth


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("owner", "owner"),
        ("OWNER", "owner"),
        ("\u3000Owner\u3000", "owner"),  # NFKC turns ideographic spaces into spaces
        ("owner\n", "owner"),  # trailing newline is trimmed, never matched by `$`
        ("\u212aanas", "kanas"),  # KELVIN SIGN folds to k
        ("\ufb01sh", "fish"),  # ligature expands under NFKC
        ("Stra\u00dfe", "strasse"),  # casefold, not lower
        ("a.b_c-d", "a.b_c-d"),
        ("0wner", "0wner"),
        ("abc", "abc"),
        ("x" * 64, "x" * 64),
    ],
)
def test_normalize_login_accepts(raw, expected):
    assert normalize_login(raw) == expected


@pytest.mark.parametrize(
    "bad",
    [
        "ab",
        "a b c",
        "-owner",
        "x" * 65,
        "",
        "   ",
        ".owner",
        "_owner",
        "ow ner",
        "own\nner",
        "owner@home",
        "\u00f6mer",
        "owner/../x",
        "owner\x00",  # strip() does not remove NUL
        "\u0130wner",  # casefold gives "i" plus U+0307, which is not in the pattern
        "\ud800ownr",  # lone surrogate, as a JSON escape can produce
    ],
)
def test_normalize_login_rejects(bad):
    with pytest.raises(ValidationFailed):
        normalize_login(bad)


def test_normalize_login_error_names_the_field_and_hides_the_input():
    raw = "n0t a l0gin!"
    with pytest.raises(ValidationFailed) as caught:
        normalize_login(raw)
    [error] = caught.value.errors
    assert error.loc == ("login",)
    assert error.code == "invalid_login"
    assert caught.value.code == "validation_failed"
    for text in (error.message, str(caught.value), repr(caught.value)):
        assert raw not in text
        assert "l0gin" not in text


def test_login_fingerprint_is_hmac_sha256_under_the_key():
    # RFC 4231 test case 6: a 131-byte key, longer than the block size.
    key = b"\xaa" * 131
    data = "Test Using Larger Than Block-Size Key - Hash Key First"
    assert login_fingerprint(data, key) == bytes.fromhex(
        "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54"
    )


def test_login_fingerprint_is_32_bytes_and_depends_on_login_and_key():
    key = bytes(range(32))
    other_key = bytes(range(1, 33))
    assert len(login_fingerprint("owner", key)) == 32
    assert login_fingerprint("owner", key) == login_fingerprint("owner", key)
    assert login_fingerprint("owner", key) != login_fingerprint("owner2", key)
    assert login_fingerprint("owner", key) != login_fingerprint("owner", other_key)
    # Not the plain SHA-256, which a dictionary could reverse from a backup.
    assert login_fingerprint("owner", key) != hashlib.sha256(b"owner").digest()


def test_login_fingerprint_refuses_a_short_key():
    with pytest.raises(ValueError, match="at least 32 bytes"):
        login_fingerprint("owner", b"\x01" * 31)


def test_login_fingerprint_never_raises_for_text_without_a_utf8_form():
    # A lone surrogate has no UTF-8 form. Sign-in fingerprints whatever was typed.
    assert len(login_fingerprint("\ud800ownr", bytes(range(32)))) == 32


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (" OWNER ", "owner"),
        ("\uff4f\uff57\uff4e\uff45\uff52", "owner"),
        ("a b", "a b"),  # folded, but not checked
        ("", ""),
        ("owner\x00", "owner\x00"),
    ],
)
def test_fold_login_applies_nfkc_trim_and_casefold_without_checking(raw, expected):
    assert fold_login(raw) == expected


@pytest.mark.parametrize(
    ("login", "valid"),
    [("owner", True), ("a b", False), ("", False), ("OWNER", False), ("x" * 65, False)],
)
def test_is_valid_login_checks_the_pattern_of_a_folded_login(login, valid):
    assert is_valid_login(login) is valid


def test_normalize_login_is_fold_then_check():
    for raw in (" Owner ", "\u212aanas", "Stra\u00dfe"):
        assert normalize_login(raw) == fold_login(raw)
        assert is_valid_login(fold_login(raw))
