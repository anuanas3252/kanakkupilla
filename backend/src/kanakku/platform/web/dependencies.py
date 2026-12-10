"""Route dependencies that read what `security_gate` put on the request (SR-01, SR-32).

A route takes its principal from `current_principal`, never from the request body,
path, or query (PRV-04). A route that needs a recent step-up takes it from
`require_step_up` instead.
"""

from datetime import datetime, timedelta
from typing import Final

from fastapi import Request

from kanakku.kernel.errors import StepUpRequired, Unauthenticated
from kanakku.platform.security.principal import Principal
from kanakku.platform.web.gate import gate_config

STEP_UP_WINDOW: Final = timedelta(minutes=5)


def current_principal(request: Request) -> Principal:
    """The principal the gate resolved. Without one the request is unauthenticated."""
    principal = getattr(request.state, "principal", None)
    if not isinstance(principal, Principal):
        raise Unauthenticated()
    return principal


def require_step_up(request: Request) -> Principal:
    """The principal, if its session passed step-up less than 5 minutes ago.

    Otherwise raise `StepUpRequired` (401 `step_up_required`). The window is
    `step_up_at <= now < step_up_at + STEP_UP_WINDOW`, with `now` from the gate's
    clock; a step-up time in the future counts as none.
    """
    principal = current_principal(request)
    step_up_at = getattr(request.state, "step_up_at", None)
    if not isinstance(step_up_at, datetime):
        raise StepUpRequired()
    now = gate_config(request).clock.now()
    if not step_up_at <= now < step_up_at + STEP_UP_WINDOW:
        raise StepUpRequired()
    return principal
