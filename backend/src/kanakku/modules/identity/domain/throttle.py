"""Sign-in throttle (AD-17, SEC-07; DELIVERY Appendix C, call 9).

Every failed sign-in or step-up counts, whatever login was typed. The first 5
failures in the window cost nothing. Failure 6 waits 1 second, and the wait doubles with
each further failure, up to 900 seconds. These functions only compute the wait. The
caller counts the failures in `THROTTLE_WINDOW` and passes the count and the time of the
last one.
"""

from datetime import datetime, timedelta
from typing import Final

FREE_FAILURES: Final = 5
THROTTLE_WINDOW: Final = timedelta(minutes=15)
MAX_DELAY: Final = timedelta(seconds=900)

_ONE_SECOND: Final = timedelta(seconds=1)
# 2 ** _CAP_EXPONENT is the first power of two above MAX_DELAY in seconds. Capping the
# exponent first keeps a huge failure count from building an overflowing timedelta.
_CAP_EXPONENT: Final = int(MAX_DELAY / _ONE_SECOND).bit_length()


def signin_delay(failures: int) -> timedelta:
    """Return how long to wait after the last of `failures` failures.

    It is zero up to `FREE_FAILURES`, then 1 s, 2 s, 4 s, and so on, up to `MAX_DELAY`.
    """
    exponent = failures - FREE_FAILURES - 1
    if exponent < 0:
        return timedelta(0)
    if exponent >= _CAP_EXPONENT:
        return MAX_DELAY
    return min(timedelta(seconds=1 << exponent), MAX_DELAY)


def retry_after_seconds(
    *, failures: int, last_failure_at: datetime | None, now: datetime
) -> int:
    """Return 0 when a sign-in attempt is allowed now, else the whole seconds to wait.

    The wait is the delay after `last_failure_at` less the time that has passed, rounded
    up. A `last_failure_at` after `now` (a clock that stepped back) never waits longer
    than the delay itself.
    """
    delay = signin_delay(failures)
    if last_failure_at is None or delay <= timedelta(0):
        return 0
    remaining = min(last_failure_at + delay - now, delay)
    if remaining <= timedelta(0):
        return 0
    # Ceiling division on timedeltas stays exact. Float division would not.
    return -((-remaining) // _ONE_SECOND)
