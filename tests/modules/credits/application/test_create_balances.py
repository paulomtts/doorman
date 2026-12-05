"""Use case: an app makes its balances, or sets the settings of ones it already has."""

import pytest

from app.kernel.refill import DAILY, STEADY, Refill
from app.modules.credits.contract import CreateBalances, Created, Full, NewBalances, ReadBalances, Rejected, Unreachable
from tests.modules.credits.application.helpers import billing_s, controller
from tests.modules.credits.builders import HOURLY_100, NOW, a_balance, seconds_later

NAME = "A balance's name is 1 to 200 characters, with no control or surrogate characters."
CAPACITY = "The capacity must be a whole number from 1 to 1000000000000."
STEADY_BOUNDS = "A steady refill adds 1 to 1000000000000 credits every 1 to 31536000 seconds."


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(), CreateBalances("billing", NewBalances(("ai",), 10, Refill())), Created(), id="a new balance is created"),
        pytest.param(
            dict(balances=[a_balance(amount=3)]),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(), start=2)),
            Created(),
            id="an existing balance is set again",
        ),
        pytest.param(
            dict(balances=[a_balance(amount=3)]),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(), start=11)),
            Rejected("The start must be a whole number from 0 to the capacity."),
            id="a start above the capacity is refused, even for a balance that exists",
        ),
        pytest.param(
            dict(balances=[a_balance("a")], ceiling=1),
            CreateBalances("billing", NewBalances(("b",), 10, Refill())),
            Full("An app may hold 1,000,000 balances at most."),
            id="one balance past the ceiling is refused",
        ),
        pytest.param(
            dict(balances=[a_balance("a")], ceiling=1),
            CreateBalances("billing", NewBalances(("a",), 20, Refill())),
            Created(),
            id="the ceiling counts only new balances",
        ),
        pytest.param(
            dict(), CreateBalances("billing", NewBalances(("ai",), 0, Refill())), Rejected(CAPACITY), id="a capacity of zero is refused"
        ),
        pytest.param(
            dict(),
            CreateBalances("billing", NewBalances(("ai",), 10**12 + 1, Refill())),
            Rejected(CAPACITY),
            id="a capacity over 10**12 is refused",
        ),
        pytest.param(
            dict(),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(STEADY, 0, 60))),
            Rejected(STEADY_BOUNDS),
            id="a steady refill of nothing",
        ),
        pytest.param(
            dict(),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(STEADY, 1, 0))),
            Rejected(STEADY_BOUNDS),
            id="a steady refill of no period",
        ),
        pytest.param(
            dict(),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(STEADY, 1, 31_536_001))),
            Rejected(STEADY_BOUNDS),
            id="a period over a year",
        ),
        pytest.param(
            dict(),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill("hourly"))),
            Rejected("The refill is never, steady, daily, weekly or monthly."),
            id="a mode that does not exist",
        ),
        pytest.param(
            dict(),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(DAILY, 5, 60))),
            Rejected("Only a steady refill has an amount and a period."),
            id="a reset with an amount",
        ),
        pytest.param(
            dict(), CreateBalances("billing", NewBalances(("a" * 201,), 10, Refill())), Rejected(NAME), id="a name of 201 characters"
        ),
        pytest.param(
            dict(), CreateBalances("billing", NewBalances(("a\nb",), 10, Refill())), Rejected(NAME), id="a name holding a line break"
        ),
        pytest.param(
            dict(down=True), CreateBalances("billing", NewBalances(("ai",), 10, Refill())), Unreachable(), id="the database is down"
        ),
        pytest.param(
            dict(down=True),
            CreateBalances("billing", NewBalances(("a\ud800",), 10)),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in a name never reaches the store",
        ),
    ],
)
def test_create_balances(given, when, then):
    assert controller(**given).create(when) == then


def test_a_new_balance_starts_full():
    credits = controller()
    credits.create(CreateBalances("billing", NewBalances(("ai",), 10, Refill())))
    assert credits.read(ReadBalances("billing", ("ai",))).balances == (a_balance(amount=10),)


def test_a_new_balance_starts_where_start_says():
    credits = controller()
    credits.create(CreateBalances("billing", NewBalances(("ai",), 10, Refill(), start=3)))
    assert credits.read(ReadBalances("billing", ("ai",))).balances == (a_balance(amount=3),)


@pytest.mark.parametrize(
    "held, create, read_at, read",
    [
        pytest.param(
            a_balance(amount=0, capacity=100, refill=HOURLY_100),
            CreateBalances("billing", NewBalances(("ai",), 100, HOURLY_100, start=50)),
            seconds_later(36),
            a_balance(amount=1, capacity=100, refill=HOURLY_100),
            id="the same settings touch nothing, the refill clock included",
        ),
        pytest.param(
            a_balance(amount=0, capacity=100, refill=HOURLY_100),
            CreateBalances("billing", NewBalances(("ai",), 50, HOURLY_100)),
            seconds_later(72),
            a_balance(amount=1, capacity=50, refill=HOURLY_100),
            id="a new setting adds what was earned so far and starts the refill clock now",
        ),
        pytest.param(
            a_balance(amount=10, capacity=10),
            CreateBalances("billing", NewBalances(("ai",), 4, Refill())),
            seconds_later(30),
            a_balance(amount=4, capacity=4),
            id="a capacity below the amount cuts it",
        ),
        pytest.param(
            a_balance(amount=5, capacity=10),
            CreateBalances("billing", NewBalances(("ai",), 20, Refill())),
            seconds_later(30),
            a_balance(amount=5, capacity=20),
            id="a capacity above the amount leaves it",
        ),
        pytest.param(
            a_balance(amount=5, capacity=10),
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(), start=2)),
            seconds_later(30),
            a_balance(amount=5, capacity=10),
            id="start is ignored",
        ),
        pytest.param(
            a_balance(amount=-4, capacity=10),
            CreateBalances("billing", NewBalances(("ai",), 20, Refill(DAILY))),
            seconds_later(30),
            a_balance(amount=-4, capacity=20, refill=Refill(DAILY)),
            id="a debt is kept",
        ),
    ],
)
def test_create_on_a_balance_that_exists(held, create, read_at, read):
    """The settings change 30 seconds after the balance was last refilled, and it is read at `read_at`."""
    balances = billing_s(held)
    controller(balances, now=seconds_later(30)).create(create)
    assert controller(balances, now=read_at).read(ReadBalances("billing", ("ai",))).balances == (read,)


def test_created_balances_count_once_each():
    credits = controller([a_balance("a")], ceiling=2)
    assert credits.create(CreateBalances("billing", NewBalances(("b", "b"), 10, Refill()))) == Created()
    assert credits.read(ReadBalances("billing", ("a", "b"))).balances == (a_balance("a"), a_balance("b"))


def test_a_balance_is_created_at_the_clock_s_time():
    balances = billing_s()
    controller(balances, now=NOW).create(CreateBalances("billing", NewBalances(("ai",), 100, HOURLY_100, start=0)))
    assert controller(balances, now=seconds_later(36)).read(ReadBalances("billing", ("ai",))).balances == (
        a_balance(amount=1, capacity=100, refill=HOURLY_100),
    )
