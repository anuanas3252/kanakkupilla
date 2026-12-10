"""Session rules with no I/O (ARCHITECTURE 11.2).

A session stores the class of the browser that opened it, so the owner can tell their
sessions apart in a list. It never stores the `User-Agent` text itself, which can
identify a device and which the client controls.

A session also stores when its owner last passed step-up. `step_up_valid_until` turns
that time into the end of the window the owner sees.
"""

from datetime import datetime, timedelta
from typing import Literal

type UserAgentClass = Literal["desktop", "mobile", "other"]


def classify_user_agent(ua: str | None) -> UserAgentClass:
    """`"Mobi"` in the text gives mobile, else `"Mozilla"` gives desktop, else other.

    Mobile browsers also send `Mozilla`, so `Mobi` is tested first. Both markers are
    case-sensitive, as browsers send them.
    """
    if ua is None:
        return "other"
    if "Mobi" in ua:
        return "mobile"
    if "Mozilla" in ua:
        return "desktop"
    return "other"


def step_up_valid_until(
    step_up_at: datetime | None, now: datetime, window: timedelta
) -> datetime | None:
    """When the step-up window ends, or None when no window is open at `now`.

    The window is `step_up_at <= now < step_up_at + window`, the one `require_step_up`
    applies; a step-up time in the future counts as none. `window` is passed in so
    this stays pure: the web layer owns `STEP_UP_WINDOW`.
    """
    if step_up_at is None:
        return None
    until = step_up_at + window
    return until if step_up_at <= now < until else None
