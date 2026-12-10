"""`write_audit` checks every argument before it touches the database (AUD-01, SR-20).

These tests need no database. The unit of work is never entered, so a call that passes
every check reaches `uow.session` and raises `RuntimeError` ("not open"). A call that
fails a check raises `ValueError` or `TypeError` first. The integration tests in
`tests/integration/audit/` cover the insert itself.
"""

from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from sqlalchemy import Engine, create_engine

from kanakku.kernel.ids import new_id
from kanakku.platform.audit import write_audit
from kanakku.platform.audit.writer import MAX_DETAIL_TEXT
from kanakku.platform.db.uow import UnitOfWork
from tests.factories.principals import principal_for_tests

OWNER_A = UUID("01900000-0000-7000-8000-00000000000a")
OWNER_B = UUID("01900000-0000-7000-8000-00000000000b")
TIMEOUT_MS = 5000
NOT_OPEN = "not open"


@pytest.fixture(scope="module")
def engine() -> Iterator[Engine]:
    """An engine that never connects: no test enters a unit of work."""
    engine = create_engine("postgresql+psycopg://")
    yield engine
    engine.dispose()


@pytest.fixture
def owner_uow(engine: Engine) -> UnitOfWork:
    return UnitOfWork(
        engine, principal_for_tests(OWNER_A), statement_timeout_ms=TIMEOUT_MS
    )


@pytest.fixture
def no_principal_uow(engine: Engine) -> UnitOfWork:
    return UnitOfWork(engine, None, statement_timeout_ms=TIMEOUT_MS)


def _write(uow: UnitOfWork, **overrides: Any) -> UUID:
    """Call write_audit with valid arguments, changed by `overrides`."""
    arguments: dict[str, Any] = {"action": "auth.signin", **overrides}
    return write_audit(uow, **arguments)


def _reaches_the_session(uow: UnitOfWork, **overrides: Any) -> None:
    with pytest.raises(RuntimeError, match=NOT_OPEN):
        _write(uow, **overrides)


# The owner -----------------------------------------------------------------------


def test_valid_call_reaches_the_session(owner_uow):
    _reaches_the_session(
        owner_uow,
        result="failure",
        object_type="identity.session",
        object_id=new_id(),
        details={"method": "totp", "count": 3, "revoked": True},
    )


def test_requires_an_owner(no_principal_uow):
    with pytest.raises(ValueError, match="owner"):
        _write(no_principal_uow, actor="cli")


def test_owner_id_may_repeat_the_principal_owner(owner_uow):
    _reaches_the_session(owner_uow, owner_id=OWNER_A)


def test_owner_id_must_not_differ_from_the_principal_owner(owner_uow):
    with pytest.raises(ValueError, match="owner"):
        _write(owner_uow, owner_id=OWNER_B)


@pytest.mark.parametrize("actor", ["cli", "system"])
def test_owner_id_without_a_principal_reaches_the_session(no_principal_uow, actor):
    _reaches_the_session(no_principal_uow, owner_id=OWNER_A, actor=actor)


def test_owner_actor_needs_a_principal(no_principal_uow):
    with pytest.raises(ValueError, match="principal"):
        _write(no_principal_uow, owner_id=OWNER_A, actor="owner")


@pytest.mark.parametrize("owner_id", [str(OWNER_A), OWNER_A.bytes, 1])
def test_owner_id_must_be_a_uuid(no_principal_uow, owner_id):
    with pytest.raises(TypeError):
        _write(no_principal_uow, owner_id=owner_id, actor="cli")


def test_uow_must_be_a_unit_of_work():
    with pytest.raises(TypeError):
        _write(object())  # type: ignore[arg-type]


# Action, result, actor and object ------------------------------------------------


@pytest.mark.parametrize(
    "action",
    [
        "auth.signin",
        "auth.step_up",
        "cli.owner_created",
        "auth.recovery_codes_regenerated",
        "ledger.posting.reversed",
    ],
)
def test_accepts_a_well_formed_action(owner_uow, action):
    _reaches_the_session(owner_uow, action=action)


# The table CHECK is ^[a-z_]+(\.[a-z_]+)+$; the writer applies the same rule first.
BAD_ACTIONS = [
    "Bad Action",
    "",
    "auth",
    "auth.",
    ".auth",
    "auth..signin",
    "Auth.signin",
    "auth.sign-in",
    "auth.sign in",
    "auth.v2",
    "auth.signin\n",
    "auth.signin;drop",
]


@pytest.mark.parametrize("action", BAD_ACTIONS)
def test_rejects_a_malformed_action(owner_uow, action):
    with pytest.raises(ValueError, match="action"):
        _write(owner_uow, action=action)


def test_action_must_be_a_string(owner_uow):
    with pytest.raises(TypeError):
        _write(owner_uow, action=b"auth.signin")


@pytest.mark.parametrize("result", ["ok", "SUCCESS", "", None])
def test_rejects_an_unknown_result(owner_uow, result):
    with pytest.raises(ValueError, match="result"):
        _write(owner_uow, result=result)


@pytest.mark.parametrize("actor", ["user", "OWNER", "", None])
def test_rejects_an_unknown_actor(owner_uow, actor):
    with pytest.raises(ValueError, match="actor"):
        _write(owner_uow, actor=actor)


@pytest.mark.parametrize(
    "object_type", ["Posting", "posting id", "", "posting\n", "a.b."]
)
def test_rejects_a_malformed_object_type(owner_uow, object_type):
    with pytest.raises(ValueError, match="object_type"):
        _write(owner_uow, object_type=object_type)


@pytest.mark.parametrize("object_id", [str(OWNER_A), 1])
def test_object_id_must_be_a_uuid(owner_uow, object_id):
    with pytest.raises(TypeError):
        _write(owner_uow, object_id=object_id)


# Details: no secrets, tokens, passwords or money (SECURITY 3, SR-20) -------------


def test_details_must_be_a_mapping(owner_uow):
    with pytest.raises(TypeError):
        _write(owner_uow, details=[("reason", "bad_code")])


@pytest.mark.parametrize("key", [1, b"reason", None])
def test_detail_keys_must_be_strings(owner_uow, key):
    with pytest.raises(TypeError):
        _write(owner_uow, details={key: "x"})


@pytest.mark.parametrize("key", ["Reason", "re ason", "", "a-b", "reason\n", "1st"])
def test_rejects_a_malformed_detail_key(owner_uow, key):
    with pytest.raises(ValueError, match="key"):
        _write(owner_uow, details={key: "x"})


@pytest.mark.parametrize(
    "key",
    [
        "password",
        "new_password",
        "passphrase",
        "secret",
        "totp_secret",
        "token",
        "session_token",
        "csrf_token",
        "cookie",
        "credentials",
        "totp_code",
        "otp_code",
        "recovery_code",
        "recovery_codes",
        "private_key",
        "api_key",
        "amount",
        "balance",
        "payee",
        "prompt",
        "transcript",
    ],
)
def test_rejects_a_detail_key_that_names_a_secret_or_money(owner_uow, key):
    with pytest.raises(ValueError, match="key"):
        _write(owner_uow, details={key: "x"})


@pytest.mark.parametrize(
    "value",
    [1.5, Decimal("12.50"), None, [1], {"a": 1}, b"x", new_id()],
    ids=["float", "decimal", "none", "list", "dict", "bytes", "uuid"],
)
def test_detail_values_are_str_int_or_bool(owner_uow, value):
    with pytest.raises(TypeError):
        _write(owner_uow, details={"reason": value})


@pytest.mark.parametrize("value", ["a\nb", "\x00", "\ud800", "tab\there", "\u202e"])
def test_rejects_a_detail_text_with_control_characters(owner_uow, value):
    with pytest.raises(ValueError, match="detail"):
        _write(owner_uow, details={"reason": value})


def test_rejects_a_long_detail_text(owner_uow):
    with pytest.raises(ValueError, match="detail"):
        _write(owner_uow, details={"reason": "x" * (MAX_DETAIL_TEXT + 1)})


def test_accepts_a_detail_text_at_the_limit(owner_uow):
    _reaches_the_session(owner_uow, details={"reason": "x" * MAX_DETAIL_TEXT})


def test_accepts_empty_details(owner_uow):
    _reaches_the_session(owner_uow, details={})
