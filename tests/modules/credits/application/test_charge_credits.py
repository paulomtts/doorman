"""Use case: an app charges its balances a cost known only afterwards."""

import pytest

from app.modules.credits.contract import ChargeCredits, Charged, Missing, Rejected, Unreachable
from tests.modules.credits.application.helpers import controller
from tests.modules.credits.builders import a_balance


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(balances=[a_balance(amount=10)]),
            ChargeCredits("billing", {"ai": 40}),
            Charged({"ai": -30}),
            id="a charge may go below zero",
        ),
        pytest.param(dict(), ChargeCredits("billing", {"ai": 1}), Missing(("ai",)), id="a balance that does not exist is missing"),
        pytest.param(
            dict(balances=[a_balance()]),
            ChargeCredits("billing", {"ai": 10**12 + 1}),
            Rejected("Each amount must be a whole number from 1 to 1000000000000."),
            id="an amount over 10**12 is refused",
        ),
        pytest.param(dict(down=True), ChargeCredits("billing", {"ai": 1}), Unreachable(), id="the database is down"),
        pytest.param(
            dict(down=True),
            ChargeCredits("billing", {"a\ud800": 1}),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in a name never reaches the store",
        ),
        pytest.param(
            dict(down=True),
            ChargeCredits("billing", {"ai": 1}, key="k\ud800"),
            Rejected("A key is 1 to 100 characters, with no control or surrogate characters."),
            id="a lone surrogate in a key never reaches the store",
        ),
    ],
)
def test_charge_credits(given, when, then):
    assert controller(**given).charge(when) == then
