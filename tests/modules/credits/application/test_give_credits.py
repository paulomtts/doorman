"""Use case: an app puts credits back into its balances."""

import pytest

from app.modules.credits.contract import GiveCredits, Given, Missing, Rejected, Unreachable
from tests.modules.credits.application.helpers import controller
from tests.modules.credits.builders import a_balance


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(balances=[a_balance(amount=8)]), GiveCredits("billing", {"ai": 5}), Given({"ai": 10}), id="never above capacity"),
        pytest.param(
            dict(balances=[a_balance(amount=-4)]), GiveCredits("billing", {"ai": 3}), Given({"ai": -1}), id="a give pays off a debt"
        ),
        pytest.param(dict(), GiveCredits("billing", {"ai": 1}), Missing(("ai",)), id="a balance that does not exist is missing"),
        pytest.param(
            dict(balances=[a_balance()]),
            GiveCredits("billing", {"ai": -1}),
            Rejected("Each amount must be a whole number from 1 to 1000000000000."),
            id="a negative amount is refused",
        ),
        pytest.param(dict(down=True), GiveCredits("billing", {"ai": 1}), Unreachable(), id="the database is down"),
        pytest.param(
            dict(down=True),
            GiveCredits("billing", {"a\ud800": 1}),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in a name never reaches the store",
        ),
        pytest.param(
            dict(down=True),
            GiveCredits("billing", {"ai": 1}, key="k\ud800"),
            Rejected("A key is 1 to 100 characters, with no control or surrogate characters."),
            id="a lone surrogate in a key never reaches the store",
        ),
    ],
)
def test_give_credits(given, when, then):
    assert controller(**given).give(when) == then
