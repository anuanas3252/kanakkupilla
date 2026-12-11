from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from kanakku.kernel.ids import new_id
from kanakku.modules.identity.public.schemas import (
    MAX_SESSIONS_LISTED,
    PasswordChangeRequest,
    RecoveryCodesView,
    RevokeAllRequest,
    SessionList,
    SessionListItem,
    SessionView,
    SignInRequest,
    StepUpRequest,
    TotpConfirmRequest,
    TotpEnrolmentView,
)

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


def test_sign_in_repr_hides_the_login():
    # The owner may type the password into the login field by mistake.
    typed = "fake-password-in-the-login-field"
    request = SignInRequest.model_validate(
        {"login": typed, "password": PASSWORD, "totp_code": "135790"}
    )
    assert request.login == typed
    assert typed not in repr(request)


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


def step_up(**fields: object) -> StepUpRequest:
    return StepUpRequest.model_validate(
        {"password": PASSWORD, "totp_code": "123456", **fields}
    )


def test_step_up_needs_the_password_and_a_totp_code():
    request = step_up()
    assert (request.password, request.totp_code) == (PASSWORD, "123456")
    schema = StepUpRequest.model_json_schema()
    assert set(schema["required"]) == {"password", "totp_code"}
    assert schema["additionalProperties"] is False
    for missing in ("password", "totp_code"):
        fields = {"password": PASSWORD, "totp_code": "123456"}
        del fields[missing]
        with pytest.raises(ValidationError) as caught:
            StepUpRequest.model_validate(fields)
        assert error_types(caught.value) == {"missing"}


@pytest.mark.parametrize(
    "code",
    [
        "12345",
        "1234567",
        "12345a",
        "123 456",
        "123456\n",
        "\u0661\u0662\u0663\u0664\u0665\u0666",  # Arabic-Indic digits
        "\uff11\uff12\uff13\uff14\uff15\uff16",  # full-width digits
        None,
    ],
)
def test_step_up_code_is_six_ascii_digits(code):
    with pytest.raises(ValidationError):
        step_up(totp_code=code)


def test_step_up_password_has_the_coarse_cap_of_sign_in():
    step_up(password="x" * 4096)
    with pytest.raises(ValidationError) as caught:
        step_up(password="x" * 4097)
    assert error_types(caught.value) == {"string_too_long"}


@pytest.mark.parametrize("extra", ["recovery_code", "owner_id", "session_id"])
def test_step_up_takes_no_other_field(extra):
    with pytest.raises(ValidationError) as caught:
        step_up(**{extra: "aaaa-bbbb-cccc"})
    assert error_types(caught.value) == {"extra_forbidden"}


def test_step_up_repr_hides_the_credentials():
    text = repr(step_up(totp_code="135790"))
    for secret in (PASSWORD, "135790"):
        assert secret not in text


def test_revoke_all_keeps_the_current_session_unless_told_otherwise():
    assert RevokeAllRequest().keep_current is True
    assert RevokeAllRequest.model_validate({}).keep_current is True
    assert (
        RevokeAllRequest.model_validate({"keep_current": False}).keep_current is False
    )


@pytest.mark.parametrize("value", ["yes", "false", "0", 0, 1, None])
def test_keep_current_is_a_real_boolean(value):
    # A lax parse would turn "false" or 0 into a bool the caller did not mean.
    with pytest.raises(ValidationError):
        RevokeAllRequest.model_validate({"keep_current": value})


def test_revoke_all_takes_no_other_field():
    with pytest.raises(ValidationError) as caught:
        RevokeAllRequest.model_validate({"owner_id": str(new_id())})
    assert error_types(caught.value) == {"extra_forbidden"}


def list_item(**fields: object) -> dict[str, object]:
    return {
        "session_id": str(new_id()),
        "created_at": datetime(2026, 12, 10, 9, tzinfo=UTC).isoformat(),
        "last_seen_at": datetime(2026, 12, 10, 10, tzinfo=UTC).isoformat(),
        "user_agent_class": "desktop",
        "current": False,
        **fields,
    }


def test_a_session_list_item_has_no_token_field():
    item = SessionListItem.model_validate(list_item())
    assert set(SessionListItem.model_fields) == {
        "session_id",
        "created_at",
        "last_seen_at",
        "user_agent_class",
        "current",
    }
    assert item.current is False
    with pytest.raises(ValidationError):
        SessionListItem.model_validate(list_item(token_hash="00"))


def test_a_session_list_holds_at_most_one_hundred_items():
    assert MAX_SESSIONS_LISTED == 100
    SessionList.model_validate({"items": [list_item() for _ in range(100)]})
    with pytest.raises(ValidationError) as caught:
        SessionList.model_validate({"items": [list_item() for _ in range(101)]})
    assert error_types(caught.value) == {"too_long"}


# --- Credential changes (Task 20) -----------------------------------------------------


def test_password_change_takes_only_the_new_password():
    request = PasswordChangeRequest.model_validate({"new_password": PASSWORD})
    assert request.new_password == PASSWORD
    for extra in ("password", "owner_id"):
        with pytest.raises(ValidationError) as caught:
            PasswordChangeRequest.model_validate({"new_password": PASSWORD, extra: "x"})
        assert error_types(caught.value) == {"extra_forbidden"}
    with pytest.raises(ValidationError) as caught:
        PasswordChangeRequest.model_validate({})
    assert error_types(caught.value) == {"missing"}


def test_password_change_has_the_coarse_cap_of_sign_in():
    # The 12 to 1,024 rule after NFKC is the command's (`validate_new_password`); the
    # schema only bounds the work a request can cause.
    PasswordChangeRequest(new_password="x" * 4096)
    with pytest.raises(ValidationError) as caught:
        PasswordChangeRequest(new_password="x" * 4097)
    assert error_types(caught.value) == {"string_too_long"}


def test_password_change_repr_hides_the_password():
    assert PASSWORD not in repr(PasswordChangeRequest(new_password=PASSWORD))


@pytest.mark.parametrize("code", ["12345", "1234567", "12345a", "\u0661" * 6])
def test_totp_confirm_code_is_six_ascii_digits(code):
    assert TotpConfirmRequest(totp_code="012345").totp_code == "012345"
    with pytest.raises(ValidationError):
        TotpConfirmRequest(totp_code=code)


def test_totp_confirm_takes_no_other_field_and_hides_the_code():
    with pytest.raises(ValidationError) as caught:
        TotpConfirmRequest.model_validate({"totp_code": "012345", "secret": "x"})
    assert error_types(caught.value) == {"extra_forbidden"}
    assert "012345" not in repr(TotpConfirmRequest(totp_code="012345"))


def test_the_views_hide_their_secrets_from_repr():
    codes = RecoveryCodesView(codes=[CODE])
    assert codes.codes == [CODE]
    assert CODE not in repr(codes)
    enrolment = TotpEnrolmentView(
        enrolment_id=new_id(),
        secret="SECRETBASE",
        provisioning_uri="otpauth://totp/x?secret=SECRETBASE",
        expires_at=datetime(2026, 12, 10, 10, 10, tzinfo=UTC),
    )
    assert "SECRETBASE" not in repr(enrolment)
    assert set(TotpEnrolmentView.model_fields) == {
        "enrolment_id",
        "secret",
        "provisioning_uri",
        "expires_at",
    }
