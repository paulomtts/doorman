"""Use case: limit how often a caller may ask."""

from datetime import timedelta

import pytest

from app.modules.apps.contract import Limited, Passed, Throttle
from tests.fakes.apps import FakeRateLimiter
from tests.fakes.clock import FakeClock
from tests.modules.apps.application.helpers import controller
from tests.modules.apps.builders import NOW, SECOND

DAY = 24 * 60 * 60
TEN_PAST = FakeClock(NOW + timedelta(seconds=10))


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(hits=1), Throttle("app:billing", 2), Passed(SECOND), id="a request at the limit passes"),
        pytest.param(dict(hits=40), Throttle("logs-data:billing", 100, amount=60), Passed(SECOND), id="an amount up to the limit passes"),
        pytest.param(
            dict(hits=41, clock=TEN_PAST), Throttle("logs-data:billing", 100, amount=60), Limited(50), id="an amount over the limit waits"
        ),
        pytest.param(
            dict(hits=2, clock=TEN_PAST),
            Throttle("invite-day:billing", 2, DAY, counts_refused=False),
            Limited(DAY - 10),
            id="a cap that counts only what passes still refuses",
        ),
        pytest.param(
            dict(hits=2, clock=TEN_PAST), Throttle("app:billing", 2), Limited(50), id="a request over the limit waits for the minute"
        ),
        pytest.param(
            dict(hits=2, clock=TEN_PAST), Throttle("invite-day:billing", 2, DAY), Limited(DAY - 10), id="a daily limit waits for the day"
        ),
    ],
)
def test_throttle(given, when, then):
    assert controller(**given).throttle(when) == then


def test_each_key_has_its_own_count_and_the_next_minute_starts_again():
    limiter = FakeRateLimiter()
    first = controller(limiter=limiter)
    answers = [first.throttle(Throttle(key, 1)) for key in ("app:billing", "app:billing", "app:reports")]
    later = controller(limiter=limiter, clock=FakeClock(NOW + timedelta(seconds=60)))
    assert [*answers, later.throttle(Throttle("app:billing", 1))] == [Passed(SECOND), Limited(60), Passed(SECOND), Passed(SECOND + 60)]


def test_a_daily_count_lasts_the_whole_day():
    limiter = FakeRateLimiter()
    controller(limiter=limiter).throttle(Throttle("invite-day:billing", 1, DAY))
    later = controller(limiter=limiter, clock=FakeClock(NOW + timedelta(hours=23)))
    assert later.throttle(Throttle("invite-day:billing", 1, DAY)) == Limited(3600)


def test_a_refused_hit_counts_unless_the_cap_counts_only_what_passes():
    limiter = FakeRateLimiter(hits=2)
    apps = controller(limiter=limiter)
    apps.throttle(Throttle("app:billing", 2))
    apps.throttle(Throttle("invite-day:billing", 2, DAY, counts_refused=False))
    assert limiter.counts == {("app:billing", SECOND): 3, ("invite-day:billing", SECOND): 2}


class CountsDown(FakeRateLimiter):
    def hit(self, key, window, amount=1):
        raise RuntimeError("the database is down")


def test_a_count_that_cannot_be_kept_is_an_error_not_a_pass():
    with pytest.raises(RuntimeError):
        controller(limiter=CountsDown()).throttle(Throttle("app:billing", 600))
