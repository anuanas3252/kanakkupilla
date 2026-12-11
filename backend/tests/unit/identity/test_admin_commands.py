"""The admin commands check their input before they hash or touch the database
(Task 16; rulings T15/T16/T20).

`validate_new_password` runs before `hash_password`, so a password that breaks the rules
costs no Argon2 time, and the unit of work is never opened. The factory below fails the
test if it is called. The integration tests in `tests/integration/cli` cover the writes.
"""

from datetime import UTC, datetime
from typing import NoReturn

import pytest

from kanakku.kernel.clock import FixedClock
from kanakku.kernel.errors import ValidationFailed
from kanakku.kernel.ids import new_id
from kanakku.modules.identity import commands
from kanakku.modules.identity.commands import create_owner, set_maintenance_admin
from kanakku.platform.security.crypto import Sealer
from kanakku.platform.security.principal import Principal

CLOCK = FixedClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC))
SEALER = Sealer({1: b"\x01" * 32}, 1)


def no_uow(principal: Principal | None) -> NoReturn:
    pytest.fail("a unit of work was opened before the input was checked")


def no_hashing(*args: object, **kwargs: object) -> NoReturn:
    pytest.fail("a secret was hashed before the input was checked")


@pytest.fixture(autouse=True)
def forbid_hashing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(commands, "hash_password", no_hashing)
    monkeypatch.setattr(commands, "hash_recovery_code", no_hashing)


@pytest.mark.parametrize(
    ("password", "code"),
    [
        ("short", "too_short"),
        ("x" * 1025, "too_long"),
        ("long enough \ud800 password", "invalid_characters"),
    ],
)
def test_create_owner_validates_the_password_before_anything_else(password, code):
    with pytest.raises(ValidationFailed) as error:
        create_owner(no_uow, SEALER, CLOCK, login="owner", password=password)

    [field_error] = error.value.errors
    assert field_error.loc == ("password",)
    assert field_error.code == code


def test_create_owner_validates_the_login_before_anything_else():
    with pytest.raises(ValidationFailed) as error:
        create_owner(
            no_uow, SEALER, CLOCK, login="not a login", password="long enough password"
        )

    [field_error] = error.value.errors
    assert field_error.loc == ("login",)
    assert field_error.code == "invalid_login"


@pytest.mark.parametrize("reason", ["x" * 201, "two\nlines", "nul\x00byte", "\u202e"])
def test_set_maintenance_admin_validates_the_reason_before_the_database(reason):
    with pytest.raises(ValidationFailed) as error:
        set_maintenance_admin(no_uow, enabled=True, reason=reason)

    [field_error] = error.value.errors
    assert field_error.loc == ("reason",)
    assert reason not in field_error.message


def test_owner_created_repr_hides_the_secrets():
    secret = "FAKESECRETFORREPRTEST234567ABCDE"
    uri = f"otpauth://totp/Kanakkupilla:owner?secret={secret}&issuer=Kanakkupilla"
    codes = ["fake-code-aaaa", "fake-code-bbbb"]
    owner_id = new_id()
    created = commands.OwnerCreated(
        owner_id=owner_id,
        login="owner",
        totp_secret=secret,
        provisioning_uri=uri,
        recovery_codes=codes,
    )
    text = repr(created)
    for value in (secret, uri, *codes):
        assert value not in text
    # The fields that are not secret are still shown.
    assert str(owner_id) in text
    assert "login='owner'" in text
