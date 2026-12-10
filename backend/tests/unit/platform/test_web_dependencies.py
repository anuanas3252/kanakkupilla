"""`current_principal` and `require_step_up` read what the gate left on the request.

Step-up lasts 5 minutes (Global Constraints). The window ends exactly 5 minutes after
`step_up_at`, as the session expiry bounds do.
"""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi import FastAPI, Request

from kanakku.kernel.clock import FixedClock
from kanakku.kernel.errors import StepUpRequired, Unauthenticated
from kanakku.kernel.ids import new_id
from kanakku.platform.db.uow import UnitOfWork
from kanakku.platform.security.crypto import derive_key
from kanakku.platform.security.principal import Principal
from kanakku.platform.web.dependencies import (
    STEP_UP_WINDOW,
    current_principal,
    require_step_up,
)
from kanakku.platform.web.gate import GateConfig
from tests.factories.principals import principal_for_tests

T0 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
TICK = timedelta(microseconds=1)


def no_database(principal: Principal | None) -> UnitOfWork:
    pytest.fail("a dependency opened a unit of work")


def request_at(now: datetime, **state: object) -> Request:
    app = FastAPI()
    app.state.gate = GateConfig(
        public_origin="https://kanakku.test",
        csrf_key=derive_key(b"\x01" * 32, b"csrf"),
        session_idle=timedelta(minutes=30),
        uow=no_database,
        clock=FixedClock(now),
        maintenance=lambda: False,
    )
    scope = {"type": "http", "app": app, "method": "GET", "headers": [], "state": {}}
    request = Request(scope)
    for name, value in state.items():
        setattr(request.state, name, value)
    return request


def test_step_up_window_is_five_minutes():
    assert timedelta(minutes=5) == STEP_UP_WINDOW


def test_current_principal_returns_the_gate_principal():
    principal = principal_for_tests(new_id())
    assert current_principal(request_at(T0, principal=principal)) is principal


@pytest.mark.parametrize("value", [None, "owner", object()], ids=["none", "str", "obj"])
def test_current_principal_without_a_principal_is_unauthenticated(value):
    with pytest.raises(Unauthenticated):
        current_principal(request_at(T0, principal=value))
    with pytest.raises(Unauthenticated):
        current_principal(request_at(T0))


def test_require_step_up_inside_the_window_returns_the_principal():
    principal = principal_for_tests(new_id())
    for now in (T0, T0 + STEP_UP_WINDOW - TICK):
        request = request_at(now, principal=principal, step_up_at=T0)
        assert require_step_up(request) is principal


@pytest.mark.parametrize(
    "step_up_at",
    [None, T0 - STEP_UP_WINDOW, T0 - STEP_UP_WINDOW - TICK, T0 + TICK],
    ids=["never", "window_end", "after_window", "in_the_future"],
)
def test_require_step_up_outside_the_window_raises(step_up_at):
    principal = principal_for_tests(new_id())
    request = request_at(T0, principal=principal, step_up_at=step_up_at)
    with pytest.raises(StepUpRequired):
        require_step_up(request)


def test_require_step_up_without_a_principal_is_unauthenticated():
    with pytest.raises(Unauthenticated):
        require_step_up(request_at(T0, step_up_at=T0))
