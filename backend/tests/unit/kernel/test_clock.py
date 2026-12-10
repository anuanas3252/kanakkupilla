from datetime import UTC, datetime, timedelta, timezone

import pytest

from kanakku.kernel.clock import Clock, FixedClock, SystemClock


def test_fixed_clock_rejects_naive_and_advances():
    with pytest.raises(ValueError):
        FixedClock(datetime(2026, 12, 10, 10, 0))
    c = FixedClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC))
    c.advance(timedelta(minutes=31))
    assert c.now() == datetime(2026, 12, 10, 10, 31, tzinfo=UTC)


def test_fixed_clock_holds_still_until_advanced():
    c = FixedClock(datetime(2026, 12, 10, 10, 0, tzinfo=UTC))
    assert c.now() == c.now()


def test_fixed_clock_returns_utc_even_for_another_offset():
    plus_five_thirty = timezone(timedelta(hours=5, minutes=30))
    c = FixedClock(datetime(2026, 12, 10, 15, 30, tzinfo=plus_five_thirty))
    assert c.now().utcoffset() == timedelta(0)
    assert c.now() == datetime(2026, 12, 10, 10, 0, tzinfo=UTC)


def test_system_clock_is_aware_utc_and_current():
    before = datetime.now(UTC)
    now = SystemClock().now()
    after = datetime.now(UTC)
    assert now.utcoffset() == timedelta(0)
    assert before <= now <= after


def test_both_clocks_satisfy_the_clock_protocol():
    fixed = FixedClock(datetime(2026, 12, 10, tzinfo=UTC))
    clocks: list[Clock] = [SystemClock(), fixed]
    assert all(c.now().tzinfo is not None for c in clocks)
