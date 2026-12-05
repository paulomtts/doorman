"""Use case: an app reads its balances as of now."""

import pytest

from app.modules.credits.contract import BalancesRead, Missing, ReadBalances, Rejected, Unreachable
from tests.modules.credits.application.helpers import controller
from tests.modules.credits.builders import HOURLY_100, a_balance, seconds_later


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(balances=[a_balance("a", 3), a_balance("b", 4)]),
            ReadBalances("billing", ("b", "a")),
            BalancesRead((a_balance("b", 4), a_balance("a", 3))),
            id="the balances come back in the order named",
        ),
        pytest.param(
            dict(balances=[a_balance(amount=0, capacity=100, refill=HOURLY_100)], now=seconds_later(36)),
            ReadBalances("billing", ("ai",)),
            BalancesRead((a_balance(amount=1, capacity=100, refill=HOURLY_100),)),
            id="the amount is as of now",
        ),
        pytest.param(
            dict(balances=[a_balance("a")]), ReadBalances("billing", ("a", "ia")), Missing(("ia",)), id="a name with no balance is missing"
        ),
        pytest.param(dict(), ReadBalances("billing", ()), Rejected("Name 1 to 100 balances at a time."), id="no name is refused"),
        pytest.param(dict(down=True), ReadBalances("billing", ("ai",)), Unreachable(), id="the database is down"),
        pytest.param(
            dict(down=True),
            ReadBalances("billing", ("ai", "a\ud800")),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in a name never reaches the store",
        ),
    ],
)
def test_read_balances(given, when, then):
    assert controller(**given).read(when) == then
