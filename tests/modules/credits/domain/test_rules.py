from contextlib import nullcontext
from functools import partial

import pytest

from app.kernel.refill import DAILY, MONTHLY, NEVER, STEADY, WEEKLY, Refill
from app.modules.credits.domain.errors import BalanceInvalid
from app.modules.credits.domain.rules import BalanceRules

PASSES = nullcontext()
YEAR = 31_536_000
HOURLY = Refill(STEADY, 100, 3600)


def refused():
    return pytest.raises(BalanceInvalid)


@pytest.mark.parametrize(
    "call, raises",
    [
        pytest.param(partial(BalanceRules.check_names, ["ai"]), PASSES, id="one name passes"),
        pytest.param(partial(BalanceRules.check_names, [f"n{i}" for i in range(100)]), PASSES, id="100 names pass"),
        pytest.param(partial(BalanceRules.check_names, [f"n{i}" for i in range(101)]), refused(), id="101 names are refused"),
        pytest.param(partial(BalanceRules.check_names, []), refused(), id="no name is refused"),
        pytest.param(partial(BalanceRules.check_names, "ai"), refused(), id="a bare string is not a list of names"),
        pytest.param(partial(BalanceRules.check_names, ["a" * 200]), PASSES, id="a name of 200 characters passes"),
        pytest.param(partial(BalanceRules.check_names, ["a" * 201]), refused(), id="a name of 201 characters is refused"),
        pytest.param(partial(BalanceRules.check_names, [""]), refused(), id="an empty name is refused"),
        pytest.param(partial(BalanceRules.check_names, ["ação 1", "a/b", "50%_off"]), PASSES, id="spaces, accents and symbols pass"),
        pytest.param(partial(BalanceRules.check_names, ["a\nb"]), refused(), id="a line break is refused"),
        pytest.param(partial(BalanceRules.check_names, ["a\x00b"]), refused(), id="a null character is refused"),
        pytest.param(partial(BalanceRules.check_names, ["a\x7fb"]), refused(), id="a delete character is refused"),
        pytest.param(partial(BalanceRules.check_names, [7]), refused(), id="a number is not a name"),
        pytest.param(partial(BalanceRules.check_names, ["a\ud800b"]), refused(), id="a lone surrogate is refused"),
        pytest.param(partial(BalanceRules.check_names, ["a\udfffb"]), refused(), id="a lone low surrogate is refused"),
        pytest.param(partial(BalanceRules.check_names, ["ok 😀"]), PASSES, id="a character beyond the basic plane passes"),
        pytest.param(partial(BalanceRules.check_settings, 1, Refill(), None), PASSES, id="a capacity of 1 passes"),
        pytest.param(partial(BalanceRules.check_settings, 10**12, Refill(), None), PASSES, id="a capacity of 10**12 passes"),
        pytest.param(partial(BalanceRules.check_settings, 0, Refill(), None), refused(), id="a capacity of 0 is refused"),
        pytest.param(partial(BalanceRules.check_settings, 10**12 + 1, Refill(), None), refused(), id="a capacity over 10**12 is refused"),
        pytest.param(partial(BalanceRules.check_settings, True, Refill(), None), refused(), id="a bool is not a capacity"),
        pytest.param(partial(BalanceRules.check_settings, 1.5, Refill(), None), refused(), id="a fraction is not a capacity"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(NEVER), None), PASSES, id="never passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(DAILY), None), PASSES, id="daily passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(WEEKLY), None), PASSES, id="weekly passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(MONTHLY), None), PASSES, id="monthly passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill("hourly"), None), refused(), id="an unknown mode is refused"),
        pytest.param(
            partial(BalanceRules.check_settings, 10, Refill(DAILY, 5, 0), None), refused(), id="a reset with an amount is refused"
        ),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(NEVER, 0, 60), None), refused(), id="never with a period is refused"),
        pytest.param(partial(BalanceRules.check_settings, 10, HOURLY, None), PASSES, id="a steady refill passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(STEADY, 1, 1), None), PASSES, id="a period of a second passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(STEADY, 1, YEAR), None), PASSES, id="a period of a year passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(STEADY, 1, YEAR + 1), None), refused(), id="a period over a year"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(STEADY, 0, 60), None), refused(), id="a steady refill of nothing"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(STEADY, 1, 0), None), refused(), id="a steady refill with no period"),
        pytest.param(
            partial(BalanceRules.check_settings, 10, Refill(STEADY, 10**12 + 1, 60), None), refused(), id="a steady amount over 10**12"
        ),
        pytest.param(
            partial(BalanceRules.check_settings, 10, Refill(STEADY, True, 60), None), refused(), id="a bool is not a steady amount"
        ),
        pytest.param(partial(BalanceRules.check_settings, 10, "never", None), refused(), id="a refill must be a Refill"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(), 0), PASSES, id="a start of 0 passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(), 10), PASSES, id="a start at the capacity passes"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(), 11), refused(), id="a start above the capacity is refused"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(), -1), refused(), id="a negative start is refused"),
        pytest.param(partial(BalanceRules.check_settings, 10, Refill(), True), refused(), id="a bool is not a start"),
        pytest.param(partial(BalanceRules.check_amounts, {"ai": 1}), PASSES, id="an amount of 1 passes"),
        pytest.param(partial(BalanceRules.check_amounts, {"ai": 10**12}), PASSES, id="an amount of 10**12 passes"),
        pytest.param(partial(BalanceRules.check_amounts, {"ai": 10**12 + 1}), refused(), id="an amount over 10**12 is refused"),
        pytest.param(partial(BalanceRules.check_amounts, {"ai": 0}), refused(), id="an amount of 0 is refused"),
        pytest.param(partial(BalanceRules.check_amounts, {"ai": -1}), refused(), id="a negative amount is refused"),
        pytest.param(partial(BalanceRules.check_amounts, {"ai": True}), refused(), id="a bool is not an amount"),
        pytest.param(partial(BalanceRules.check_amounts, {"ai": 1.0}), refused(), id="a float is not an amount"),
        pytest.param(partial(BalanceRules.check_amounts, {}), refused(), id="no amount is refused"),
        pytest.param(partial(BalanceRules.check_amounts, {f"n{i}": 1 for i in range(100)}), PASSES, id="100 amounts pass"),
        pytest.param(partial(BalanceRules.check_amounts, {f"n{i}": 1 for i in range(101)}), refused(), id="101 amounts are refused"),
        pytest.param(partial(BalanceRules.check_amounts, {"a\tb": 1}), refused(), id="an amount's name is checked as a name"),
        pytest.param(partial(BalanceRules.check_key, None), PASSES, id="no key passes"),
        pytest.param(partial(BalanceRules.check_key, "k" * 100), PASSES, id="a key of 100 characters passes"),
        pytest.param(partial(BalanceRules.check_key, "k" * 101), refused(), id="a key of 101 characters is refused"),
        pytest.param(partial(BalanceRules.check_key, ""), refused(), id="an empty key is refused"),
        pytest.param(partial(BalanceRules.check_key, "a\x00b"), refused(), id="a key with a null character is refused"),
        pytest.param(partial(BalanceRules.check_key, "a\nb"), refused(), id="a key with a line break is refused"),
        pytest.param(partial(BalanceRules.check_key, "a\x9fb"), refused(), id="a key with a C1 control character is refused"),
        pytest.param(partial(BalanceRules.check_key, "ação 1"), PASSES, id="a key with spaces and accents passes"),
        pytest.param(partial(BalanceRules.check_key, "a\ud800b"), refused(), id="a key with a lone surrogate is refused"),
        pytest.param(partial(BalanceRules.check_page, "", None), PASSES, id="no prefix and no after pass"),
        pytest.param(partial(BalanceRules.check_page, "a" * 200, "a"), PASSES, id="a prefix of 200 characters passes"),
        pytest.param(partial(BalanceRules.check_page, "a" * 201, None), refused(), id="a prefix of 201 characters is refused"),
        pytest.param(partial(BalanceRules.check_page, "a\n", None), refused(), id="a prefix with a line break is refused"),
        pytest.param(partial(BalanceRules.check_page, "a\ud800", None), refused(), id="a prefix with a lone surrogate is refused"),
        pytest.param(partial(BalanceRules.check_page, "", "a\ud800"), refused(), id="an after with a lone surrogate is refused"),
        pytest.param(partial(BalanceRules.check_page, "", "a" * 201), refused(), id="after is checked as a name"),
    ],
)
def test_balance_rules(call, raises):
    with raises:
        call()
