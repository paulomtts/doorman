"""Use case: an app lists its balances, 100 a page, in name order."""

import pytest

from app.modules.credits.contract import BalancesListed, ListBalances, Rejected, Unreachable
from tests.modules.credits.application.helpers import controller
from tests.modules.credits.builders import a_balance

A_HUNDRED_AND_ONE = [a_balance(f"n{i:03}") for i in range(101)]


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(balances=A_HUNDRED_AND_ONE),
            ListBalances("billing"),
            BalancesListed(tuple(A_HUNDRED_AND_ONE[:100]), "n099"),
            id="100 a page, and the next page starts after the last name",
        ),
        pytest.param(
            dict(balances=A_HUNDRED_AND_ONE),
            ListBalances("billing", after="n099"),
            BalancesListed((a_balance("n100"),), None),
            id="after continues, and the last page has no next",
        ),
        pytest.param(
            dict(balances=[a_balance("b1"), a_balance("a2"), a_balance("a1")]),
            ListBalances("billing", prefix="a"),
            BalancesListed((a_balance("a1"), a_balance("a2")), None),
            id="a prefix filters",
        ),
        pytest.param(dict(), ListBalances("billing"), BalancesListed((), None), id="an app with no balances lists none"),
        pytest.param(
            dict(),
            ListBalances("billing", prefix="a" * 201),
            Rejected("A prefix is up to 200 characters, with no control or surrogate characters."),
            id="a prefix over 200 characters is refused",
        ),
        pytest.param(dict(down=True), ListBalances("billing"), Unreachable(), id="the database is down"),
        pytest.param(
            dict(down=True),
            ListBalances("billing", "a\ud800"),
            Rejected("A prefix is up to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in a prefix never reaches the store",
        ),
        pytest.param(
            dict(down=True),
            ListBalances("billing", "", "a\ud800"),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in after never reaches the store",
        ),
    ],
)
def test_list_balances(given, when, then):
    assert controller(**given).list(when) == then
