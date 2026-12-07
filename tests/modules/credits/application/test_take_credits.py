"""Use case: an app takes credits from its balances, all or nothing."""

import pytest

from app.kernel.refill import Refill
from app.modules.credits.contract import (
    CreateBalances,
    GiveCredits,
    Missing,
    NewBalances,
    ReadBalances,
    Rejected,
    Short,
    TakeCredits,
    Taken,
    Unreachable,
)
from tests.modules.credits.application.helpers import billing_s, controller
from tests.modules.credits.builders import HOURLY_100, a_balance


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(balances=[a_balance(amount=10)]), TakeCredits("billing", {"ai": 3}), Taken({"ai": 7}), id="enough is taken"),
        pytest.param(
            dict(balances=[a_balance(amount=2)]),
            TakeCredits("billing", {"ai": 3}),
            Short({"ai": 2}, None),
            id="short, and a balance that never refills says no wait",
        ),
        pytest.param(
            dict(balances=[a_balance(amount=0, capacity=100, refill=HOURLY_100)]),
            TakeCredits("billing", {"ai": 3}),
            Short({"ai": 0}, 108),
            id="short says when there will be enough",
        ),
        pytest.param(
            dict(balances=[a_balance("a", 5), a_balance("b", 0)]),
            TakeCredits("billing", {"a": 1, "b": 1}),
            Short({"a": 5, "b": 0}, None),
            id="a list is all or nothing",
        ),
        pytest.param(
            dict(balances=[a_balance(amount=-4)]),
            TakeCredits("billing", {"ai": 1}),
            Short({"ai": -4}, None),
            id="a debt refuses every take",
        ),
        pytest.param(dict(), TakeCredits("billing", {"ia": 1}), Missing(("ia",)), id="a misspelled name is not an empty balance"),
        pytest.param(
            dict(balances=[a_balance(capacity=10)]),
            TakeCredits("billing", {"ai": 11}),
            Rejected("A take is more than the capacity of: ai."),
            id="more than the capacity is refused",
        ),
        pytest.param(
            dict(balances=[a_balance()]),
            TakeCredits("billing", {"ai": 0}),
            Rejected("Each amount must be a whole number from 1 to 1000000000000."),
            id="zero is not an amount",
        ),
        pytest.param(
            dict(balances=[a_balance()]),
            TakeCredits("billing", {"ai": True}),
            Rejected("Each amount must be a whole number from 1 to 1000000000000."),
            id="a bool is not an amount",
        ),
        pytest.param(
            dict(balances=[a_balance()]),
            TakeCredits("billing", {f"n{i}": 1 for i in range(101)}),
            Rejected("Name 1 to 100 balances at a time."),
            id="over 100 entries are refused",
        ),
        pytest.param(
            dict(balances=[a_balance()]),
            TakeCredits("billing", {"ai": 1}, key="k" * 101),
            Rejected("A key is 1 to 100 characters, with no control or surrogate characters."),
            id="a key over 100 characters is refused",
        ),
        pytest.param(
            dict(balances=[a_balance()]),
            TakeCredits("billing", {"ai": 1}, key="a\x00b"),
            Rejected("A key is 1 to 100 characters, with no control or surrogate characters."),
            id="a key with a null character is refused",
        ),
        pytest.param(
            dict(balances=[a_balance()]),
            TakeCredits("billing", {"a\ud800": 1}),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a name with a lone surrogate is refused",
        ),
        pytest.param(dict(down=True), TakeCredits("billing", {"ai": 1}), Unreachable(), id="the database is down"),
        pytest.param(
            dict(down=True),
            TakeCredits("billing", {"a\udfff": 1}),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in a name never reaches the store",
        ),
        pytest.param(
            dict(down=True),
            TakeCredits("billing", {"ai": 1}, key="k\ud800"),
            Rejected("A key is 1 to 100 characters, with no control or surrogate characters."),
            id="a lone surrogate in a key never reaches the store",
        ),
    ],
)
def test_take_credits(given, when, then):
    assert controller(**given).take(when) == then


def test_the_same_key_returns_the_first_answer_and_takes_nothing_more():
    credits = controller([a_balance(amount=10)])
    answers = [credits.take(TakeCredits("billing", {"ai": 3}, key="k")) for _ in range(2)]
    assert answers == [Taken({"ai": 7}), Taken({"ai": 7})]
    assert credits.read(ReadBalances("billing", ("ai",))).balances == (a_balance(amount=7),)


def test_a_refused_take_leaves_no_key():
    credits = controller([a_balance(amount=2)])
    assert credits.take(TakeCredits("billing", {"ai": 3}, key="k")) == Short({"ai": 2}, None)
    credits.give(GiveCredits("billing", {"ai": 5}))
    assert credits.take(TakeCredits("billing", {"ai": 3}, key="k")) == Taken({"ai": 4})


def test_another_app_s_balance_of_the_same_name_is_untouched():
    balances = billing_s(a_balance(amount=10))
    credits = controller(balances)
    credits.create(CreateBalances("reports", NewBalances(("ai",), 5, Refill())))
    assert credits.take(TakeCredits("reports", {"ai": 5})) == Taken({"ai": 0})
    assert credits.read(ReadBalances("billing", ("ai",))).balances == (a_balance(amount=10),)


def test_a_wait_counts_only_the_balances_that_are_short():
    credits = controller([a_balance("a", 5), a_balance("b", 0, capacity=100, refill=HOURLY_100)])
    assert credits.take(TakeCredits("billing", {"a": 1, "b": 1})) == Short({"a": 5, "b": 0}, 36)
