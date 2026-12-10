import pytest

from kanakku.kernel.errors import ValidationFailed
from kanakku.modules.identity.domain.login import login_fingerprint, normalize_login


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


def test_login_fingerprint_is_the_sha256_of_the_login():
    # FIPS 180-2 test vector for "abc".
    assert login_fingerprint("abc") == bytes.fromhex(
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    )
    assert len(login_fingerprint("owner")) == 32
    assert login_fingerprint("owner") != login_fingerprint("owner2")
