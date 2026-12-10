"""Identity request and response types (ARCHITECTURE 6.2; SR-13).

Every model forbids unknown fields. The credential fields are left out of `repr`, so a
model printed in a debugger or a traceback shows no password or code.

The limits here are coarse caps that bound the work a request can cause. The rules
themselves live in `domain`: a password longer than 1,024 characters after NFKC gets
`too_long` from the sign-in command before Argon2 runs, and a login that breaks the
login pattern fails like an unknown login.
"""

from datetime import datetime
from typing import Final, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_core import PydanticCustomError

MAX_LOGIN_INPUT: Final = 128
MAX_PASSWORD_INPUT: Final = 4096
MAX_RECOVERY_CODE_INPUT: Final = 32
# ASCII digits only. In pydantic's regex engine `\d` also matches other scripts' digits.
TOTP_CODE_PATTERN: Final = r"^[0-9]{6}$"


class SignInRequest(BaseModel):
    """Login, password, and exactly one second factor: a TOTP or a recovery code."""

    model_config = ConfigDict(extra="forbid")

    login: str = Field(max_length=MAX_LOGIN_INPUT)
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
