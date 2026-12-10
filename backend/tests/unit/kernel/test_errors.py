import copy
import dataclasses
import pickle

import pytest

from kanakku.kernel.errors import (
    Conflict,
    FieldError,
    Forbidden,
    IdempotencyKeyReused,
    KanakkuError,
    NotFound,
    PreconditionRequired,
    RateLimited,
    StepUpRequired,
    Unauthenticated,
    Unavailable,
    Unexpected,
    ValidationFailed,
)

DEFAULT_CODES = {
    ValidationFailed: "validation_failed",
    IdempotencyKeyReused: "idempotency_key_reused",
    Unauthenticated: "unauthenticated",
    StepUpRequired: "step_up_required",
    Forbidden: "forbidden",
    NotFound: "not_found",
    Conflict: "conflict",
    PreconditionRequired: "precondition_required",
    RateLimited: "rate_limited",
    Unavailable: "unavailable",
    Unexpected: "unexpected",
}


def test_error_uses_default_code_and_allows_override():
    assert NotFound().code == "not_found"
    assert Conflict("stale", code="reconciled_period").code == "reconciled_period"


def test_rate_limited_requires_retry_after():
    with pytest.raises(ValueError):
        RateLimited()
    assert RateLimited(retry_after=3).retry_after == 3


@pytest.mark.parametrize(("error_type", "code"), DEFAULT_CODES.items())
def test_each_error_has_its_default_code(error_type, code):
    assert error_type.default_code == code
    error = error_type(retry_after=1) if error_type is RateLimited else error_type()
    assert error.code == code
    assert isinstance(error, KanakkuError)


def test_every_error_type_is_listed_here():
    # A new KanakkuError subclass needs a default code above and a web status.
    assert set(KanakkuError.__subclasses__()) == set(DEFAULT_CODES)


def test_detail_and_errors_are_kept():
    field = FieldError(
        loc=("body", "amount", 0), code="too_small", message="Too small."
    )
    error = ValidationFailed("Check the highlighted fields.", errors=[field])
    assert error.detail == "Check the highlighted fields."
    assert error.errors == (field,)
    assert isinstance(error.errors, tuple)


def test_defaults_are_empty():
    error = NotFound()
    assert error.detail is None
    assert error.errors == ()
    assert error.retry_after is None


def test_retry_after_is_kept_on_unavailable():
    assert Unavailable(retry_after=60).retry_after == 60


def test_override_code_does_not_change_the_class_default():
    Conflict(code="reconciled_period")
    assert Conflict().code == "conflict"


def test_error_is_an_exception_that_can_be_raised_and_caught():
    with pytest.raises(KanakkuError) as caught:
        raise NotFound("Gone.")
    assert caught.value.detail == "Gone."


def pickle_round_trip(error):
    # The bytes come from this test's own object, so unpickling them is safe.
    return pickle.loads(pickle.dumps(error))  # noqa: S301


@pytest.mark.parametrize("error_type", DEFAULT_CODES)
@pytest.mark.parametrize("clone", [copy.copy, pickle_round_trip])
def test_error_survives_copy_and_pickle(error_type, clone):
    field = FieldError(loc=("body", 0), code="c", message="m")
    original = error_type("Detail.", code="custom", errors=[field], retry_after=9)
    restored = clone(original)
    assert type(restored) is error_type
    assert restored.code == "custom"
    assert restored.detail == "Detail."
    assert restored.errors == (field,)
    assert restored.retry_after == 9


def test_field_error_is_a_frozen_value():
    field = FieldError(loc=("login",), code="invalid_login", message="Bad login.")
    assert field == FieldError(
        loc=("login",), code="invalid_login", message="Bad login."
    )
    with pytest.raises(dataclasses.FrozenInstanceError):
        field.code = "other"  # type: ignore[misc]
