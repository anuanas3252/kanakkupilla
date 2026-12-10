from datetime import UTC, datetime, timedelta

import pytest

from kanakku.modules.identity.domain.sessions import (
    classify_user_agent,
    step_up_valid_until,
)

IPHONE_SAFARI = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15"
    " (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"
)
ANDROID_CHROME = (
    "Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko)"
    " Chrome/131.0.0.0 Mobile Safari/537.36"
)
FIREFOX_LINUX = "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0"


@pytest.mark.parametrize(
    ("ua", "expected"),
    [
        (IPHONE_SAFARI, "mobile"),
        (ANDROID_CHROME, "mobile"),
        ("Mobi", "mobile"),  # "Mobi" wins even without "Mozilla"
        (FIREFOX_LINUX, "desktop"),
        ("Mozilla", "desktop"),
        ("curl/8.11.0", "other"),
        ("testclient", "other"),
        ("", "other"),
        (None, "other"),
        ("mozilla/5.0 mobi", "other"),  # the markers are case-sensitive
    ],
)
def test_classify_user_agent(ua, expected):
    assert classify_user_agent(ua) == expected


def test_classify_user_agent_returns_only_the_three_stored_classes():
    # identity.sessions.user_agent_class has a CHECK for exactly these values.
    seen = {classify_user_agent(ua) for ua in (IPHONE_SAFARI, FIREFOX_LINUX, None)}
    assert seen == {"desktop", "mobile", "other"}


NOW = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
WINDOW = timedelta(minutes=5)


def test_there_is_no_step_up_window_before_a_step_up():
    assert step_up_valid_until(None, NOW, WINDOW) is None


@pytest.mark.parametrize(
    ("age", "valid"),
    [
        (timedelta(0), True),  # the window includes its start
        (timedelta(minutes=4, seconds=59), True),
        (WINDOW - timedelta(microseconds=1), True),
        (WINDOW, False),  # and excludes its end
        (timedelta(hours=1), False),
        (-timedelta(microseconds=1), False),  # a step-up in the future counts as none
    ],
)
def test_the_step_up_window_is_half_open(age, valid):
    step_up_at = NOW - age
    expected = step_up_at + WINDOW if valid else None
    assert step_up_valid_until(step_up_at, NOW, WINDOW) == expected
