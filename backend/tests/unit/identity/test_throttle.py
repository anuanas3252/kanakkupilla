from datetime import UTC, datetime, timedelta

import pytest

from kanakku.modules.identity.domain.throttle import (
    FREE_FAILURES,
    MAX_DELAY,
    THROTTLE_WINDOW,
    retry_after_seconds,
    signin_delay,
)


def at(s: float) -> datetime:
    return datetime.fromtimestamp(s, UTC)


def test_constants():
    assert FREE_FAILURES == 5
    assert timedelta(minutes=15) == THROTTLE_WINDOW
    assert timedelta(seconds=900) == MAX_DELAY


@pytest.mark.parametrize(
    ("failures", "seconds"),
    [(0, 0), (5, 0), (6, 1), (7, 2), (15, 512), (16, 900), (100, 900)],
)
def test_signin_delay(failures, seconds):
    assert signin_delay(failures) == timedelta(seconds=seconds)


def test_the_delay_doubles_from_failure_six_until_the_cap():
    delays = [signin_delay(n).total_seconds() for n in range(6, 16)]
    assert delays == [1, 2, 4, 8, 16, 32, 64, 128, 256, 512]
    assert signin_delay(16) == MAX_DELAY


def test_the_delay_never_decreases_and_never_exceeds_the_cap():
    delays = [signin_delay(n) for n in range(0, 60)]
    assert delays == sorted(delays)
    assert max(delays) == MAX_DELAY


def test_a_huge_failure_count_does_not_overflow():
    assert signin_delay(10**9) == MAX_DELAY


def test_a_negative_failure_count_has_no_delay():
    assert signin_delay(-3) == timedelta(0)


def test_retry_after_rounds_up_and_releases():
    now = at(1_000)
    assert (
        retry_after_seconds(
            failures=6, last_failure_at=now - timedelta(milliseconds=500), now=now
        )
        == 1
    )
    assert (
        retry_after_seconds(
            failures=6, last_failure_at=now - timedelta(seconds=2), now=now
        )
        == 0
    )


def test_retry_after_is_zero_inside_the_free_failures():
    now = at(1_000)
    assert retry_after_seconds(failures=5, last_failure_at=now, now=now) == 0
    assert retry_after_seconds(failures=0, last_failure_at=None, now=now) == 0


def test_retry_after_is_zero_without_a_last_failure():
    assert retry_after_seconds(failures=9, last_failure_at=None, now=at(1_000)) == 0


@pytest.mark.parametrize(
    ("elapsed_ms", "expected"),
    [(0, 1), (1, 1), (999, 1), (1_000, 0), (1_001, 0)],
)
def test_retry_after_at_the_edge_of_a_one_second_delay(elapsed_ms, expected):
    now = at(1_000)
    last = now - timedelta(milliseconds=elapsed_ms)
    assert retry_after_seconds(failures=6, last_failure_at=last, now=now) == expected


def test_retry_after_returns_whole_seconds_remaining():
    now = at(1_000)
    # Failure 9 waits 8 s. With 1.5 s gone, 6.5 s are left, which rounds up to 7.
    last = now - timedelta(milliseconds=1_500)
    assert retry_after_seconds(failures=9, last_failure_at=last, now=now) == 7
    assert type(retry_after_seconds(failures=9, last_failure_at=last, now=now)) is int


def test_retry_after_is_the_cap_right_after_the_hundredth_failure():
    now = at(1_000)
    assert retry_after_seconds(failures=100, last_failure_at=now, now=now) == 900


def test_a_last_failure_in_the_future_never_waits_longer_than_the_delay():
    now = at(1_000)
    future = now + timedelta(hours=1)  # a clock that stepped back
    assert retry_after_seconds(failures=7, last_failure_at=future, now=now) == 2
