"""Injectable clock.

Code takes a `Clock` and never reads the time itself. Datetimes are aware UTC.
"""

from datetime import UTC, datetime, timedelta
from typing import Protocol


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class FixedClock:
    """A clock for tests. It stands still until `advance` moves it."""

    def __init__(self, at: datetime) -> None:
        if at.utcoffset() is None:
            message = "FixedClock needs a timezone-aware datetime"
            raise ValueError(message)
        self._now = at.astimezone(UTC)

    def now(self) -> datetime:
        return self._now

    def advance(self, delta: timedelta) -> None:
        self._now += delta
