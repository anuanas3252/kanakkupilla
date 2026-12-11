"""Identity request and response types (ARCHITECTURE 6.2; SR-13).

Every model forbids unknown fields. The credential fields are left out of `repr`, so a
model printed in a debugger or a traceback shows no password or code.

The limits here are coarse caps that bound the work a request can cause. The rules
themselves live in `domain`: a password longer than 1,024 characters after NFKC gets
`too_long` from the sign-in or step-up command before Argon2 runs, a new password
outside 12 to 1,024 characters after NFKC gets `too_short` or `too_long` from the
password change, and a login that breaks the login pattern fails like an unknown login.

`RecoveryCodesView` and `TotpEnrolmentView` carry secrets that the owner sees once:
the routes send them with `Cache-Control: no-store`, and their `repr` hides them.
"""

from datetime import datetime
from typing import Final, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

MAX_LOGIN_INPUT: Final = 128
MAX_PASSWORD_INPUT: Final = 4096
MAX_RECOVERY_CODE_INPUT: Final = 32
# The longest page of the session list.
MAX_SESSIONS_LISTED: Final = 100
# ASCII digits only. In pydantic's regex engine `\d` also matches other scripts' digits.
TOTP_CODE_PATTERN: Final = r"^[0-9]{6}$"


class SignInRequest(BaseModel):
    """Login, password, and exactly one second factor: a TOTP or a recovery code."""

    model_config = ConfigDict(extra="forbid")

    # The login is left out of `repr` too: the owner may type the password into it.
    login: str = Field(max_length=MAX_LOGIN_INPUT, repr=False)
    password: str = Field(max_length=MAX_PASSWORD_INPUT, repr=False)
    totp_code: str | None = Field(default=None, pattern=TOTP_CODE_PATTERN, repr=False)
    recovery_code: str | None = Field(
        default=None, max_length=MAX_RECOVERY_CODE_INPUT, repr=False
    )

    @model_validator(mode="after")
    def _exactly_one_code(self) -> Self:
        if (self.totp_code is None) == (self.recovery_code is None):
            raise PydanticCustomError(
                "exactly_one_code", "Send exactly one of totp_code and recovery_code."
            )
        return self


class SessionView(BaseModel):
    """The signed-in session. It never holds the session token, only its CSRF token."""

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    login: str
    csrf_token: str
    absolute_expires_at: datetime
    step_up_valid_until: datetime | None


class SessionListItem(BaseModel):
    """One live session of the owner, as the session list shows it.

    It holds no token and no token hash. `current` marks the session that sent the
    request.
    """

    model_config = ConfigDict(extra="forbid")

    session_id: UUID
    created_at: datetime
    last_seen_at: datetime
    user_agent_class: str
    current: bool


class SessionList(BaseModel):
    """The owner's live sessions, newest `last_seen_at` first, at most 100."""

    model_config = ConfigDict(extra="forbid")

    items: list[SessionListItem] = Field(max_length=MAX_SESSIONS_LISTED)


class RevokeAllRequest(BaseModel):
    """Revoke the owner's sessions. `keep_current=False` revokes the caller's as well.

    The flag is a strict boolean: `"false"` or `0` is refused, not guessed at.
    """

    model_config = ConfigDict(extra="forbid")

    keep_current: bool = Field(default=True, strict=True)


class StepUpRequest(BaseModel):
    """The password and a current TOTP code, to prove the owner is still there.

    There is no recovery-code form: a recovery code is for signing in.
    """

    model_config = ConfigDict(extra="forbid")

    password: str = Field(max_length=MAX_PASSWORD_INPUT, repr=False)
    totp_code: str = Field(pattern=TOTP_CODE_PATTERN, repr=False)


class PasswordChangeRequest(BaseModel):
    """The new password. The current one was proved by the step-up."""

    model_config = ConfigDict(extra="forbid")

    new_password: str = Field(max_length=MAX_PASSWORD_INPUT, repr=False)


class RecoveryCodesView(BaseModel):
    """The 10 new recovery codes, shown once. Only their hashes are stored."""

    model_config = ConfigDict(extra="forbid")

    codes: list[str] = Field(repr=False)


class TotpEnrolmentView(BaseModel):
    """A pending TOTP enrolment: the new secret, shown once, as text and as the
    `otpauth://` URI for a QR code, and when the enrolment expires."""

    model_config = ConfigDict(extra="forbid")

    enrolment_id: UUID
    secret: str = Field(repr=False)
    provisioning_uri: str = Field(repr=False)
    expires_at: datetime


class TotpConfirmRequest(BaseModel):
    """A current code of the pending secret, which proves the authenticator holds it."""

    model_config = ConfigDict(extra="forbid")

    totp_code: str = Field(pattern=TOTP_CODE_PATTERN, repr=False)
