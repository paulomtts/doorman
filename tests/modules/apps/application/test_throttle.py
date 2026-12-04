"""Use case: limit how often a caller may ask."""

from datetime import timedelta

import pytest

from app.modules.apps.contract import Limited, Passed, Throttle
from tests.fakes.apps import FakeRateLimiter
from tests.fakes.clock import FakeClock
from tests.modules.apps.application.helpers import controller
from tests.modules.apps.builders import NOW


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(hits=1), Throttle("app:billing", 2), Passed(), id="a request at the limit passes"),
        pytest.param(dict(hits=2), Throttle("app:billing", 2), Limited(), id="a request over the limit is limited"),
    ],
)
def test_throttle(given, when, then):
    assert controller(**given).throttle(when) == then


def test_each_key_has_its_own_count_and_the_next_minute_starts_again():
    limiter = FakeRateLimiter()
    first = controller(limiter=limiter)
    answers = [first.throttle(Throttle(key, 1)) for key in ("app:billing", "app:billing", "app:reports")]
    later = controller(limiter=limiter, clock=FakeClock(NOW + timedelta(seconds=60)))
    assert [*answers, later.throttle(Throttle("app:billing", 1))] == [Passed(), Limited(), Passed(), Passed()]
