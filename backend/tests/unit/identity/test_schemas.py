from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from kanakku.kernel.ids import new_id
from kanakku.modules.identity.public.schemas import SessionView, SignInRequest

PASSWORD = "correct horse battery"
CODE = "abcd-efgh-ijkl"


def sign_in(**fields: object) -> SignInRequest:
    return SignInRequest.model_validate(
        {"login": "owner", "password": PASSWORD, **fields}
    )


def error_types(error: ValidationError) -> set[str]:
    return {e["type"] for e in error.errors()}


def test_sign_in_with_a_totp_code():
    request = sign_in(totp_code="123456")
    assert (request.totp_code, request.recovery_code) == ("123456", None)


def test_sign_in_with_a_recovery_code():
    request = sign_in(recovery_code=CODE)
    assert (request.totp_code, request.recovery_code) == (None, CODE)


@pytest.mark.parametrize(
    "codes",
    [
        {},
        {"totp_code": None, "recovery_code": None},
        {"totp_code": "123456", "recovery_code": CODE},
    ],
)
def test_sign_in_needs_exactly_one_code(codes):
    with pytest.raises(ValidationError) as caught:
        sign_in(**codes)
    assert error_types(caught.value) == {"exactly_one_code"}


@pytest.mark.parametrize(
    "code",
    [
        "12345",
        "1234567",
        "12345a",
        " 123456",
        "123 456",
        "123456\n",
        "\u0661\u0662\u0663\u0664\u0665\u0666",  # Arabic-Indic digits are not ASCII
        "\uff11\uff12\uff13\uff14\uff15\uff16",  # full-width digits
    ],
)
def test_totp_code_is_six_ascii_digits(code):
    with pytest.raises(ValidationError) as caught:
        sign_in(totp_code=code)
    assert error_types(caught.value) == {"string_pattern_mismatch"}


@pytest.mark.parametrize(
    ("field", "limit"), [("login", 128), ("password", 4096), ("recovery_code", 32)]
)
def test_field_length_caps(field, limit):
    codes = {} if field == "recovery_code" else {"totp_code": "123456"}
    sign_in(**{**codes, field: "x" * limit})
    with pytest.raises(ValidationError) as caught:
        sign_in(**{**codes, field: "x" * (limit + 1)})
    assert error_types(caught.value) == {"string_too_long"}


def test_sign_in_rejects_unknown_fields():
    with pytest.raises(ValidationError) as caught:
        sign_in(totp_code="123456", owner_id=str(new_id()))
    assert error_types(caught.value) == {"extra_forbidden"}


def test_sign_in_repr_hides_the_credentials():
    text = repr(sign_in(totp_code="135790")) + repr(sign_in(recovery_code=CODE))
    for secret in (PASSWORD, "135790", CODE):
        assert secret not in text


def test_the_json_schema_marks_one_of_the_codes_as_optional():
    schema = SignInRequest.model_json_schema()
    assert set(schema["required"]) == {"login", "password"}
    assert schema["additionalProperties"] is False


def test_session_view_rejects_unknown_fields():
    view = {
        "session_id": str(new_id()),
        "login": "owner",
        "csrf_token": "t",
        "absolute_expires_at": datetime(2026, 12, 10, 22, tzinfo=UTC).isoformat(),
        "step_up_valid_until": None,
    }
    assert SessionView.model_validate(view).step_up_valid_until is None
    with pytest.raises(ValidationError):
        SessionView.model_validate({**view, "session_token": "t"})
