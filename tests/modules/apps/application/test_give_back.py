"""Use case: a hit counted for something that then failed is given back."""

from datetime import timedelta

import pytest

from app.modules.apps.contract import GiveBack, GivenBack, Passed, Throttle
from tests.fakes.apps import FakeRateLimiter
from tests.fakes.clock import FakeClock
from tests.modules.apps.application.helpers import controller
from tests.modules.apps.builders import NOW, SECOND

DAY = 24 * 60 * 60


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(hits=3), GiveBack("invite-day:billing", SECOND), GivenBack(), id="a hit is given back"),
    ],
)
def test_give_back(given, when, then):
    assert controller(**given).give_back(when) == then


def test_a_hit_given_back_is_free_again_in_its_own_window_even_after_it_ended():
    limiter = FakeRateLimiter()
    controller(limiter=limiter).throttle(Throttle("invite-day:billing", 1, DAY))
    tomorrow = controller(limiter=limiter, clock=FakeClock(NOW + timedelta(days=1)))
    tomorrow.throttle(Throttle("invite-day:billing", 1, DAY))
    tomorrow.give_back(GiveBack("invite-day:billing", SECOND))
    assert limiter.counts == {("invite-day:billing", SECOND): 0, ("invite-day:billing", SECOND + DAY): 1}
    assert controller(limiter=limiter).throttle(Throttle("invite-day:billing", 1, DAY)) == Passed(SECOND)
