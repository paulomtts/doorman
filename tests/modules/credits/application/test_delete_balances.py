"""Use case: an app removes its balances."""

import pytest

from app.modules.credits.contract import DeleteBalances, Deleted, Missing, ReadBalances, Rejected, Unreachable
from tests.modules.credits.application.helpers import controller
from tests.modules.credits.builders import a_balance


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(balances=[a_balance()]), DeleteBalances("billing", ("ai",)), Deleted(), id="a balance is deleted"),
        pytest.param(dict(), DeleteBalances("billing", ("ai",)), Deleted(), id="a name with no balance is deleted too"),
        pytest.param(
            dict(),
            DeleteBalances("billing", ("a" * 201,)),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a name too long is refused",
        ),
        pytest.param(dict(down=True), DeleteBalances("billing", ("ai",)), Unreachable(), id="the database is down"),
        pytest.param(
            dict(down=True),
            DeleteBalances("billing", ("ai", "a\ud800")),
            Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters."),
            id="a lone surrogate in a name never reaches the store",
        ),
    ],
)
def test_delete_balances(given, when, then):
    assert controller(**given).delete(when) == then


def test_a_deleted_balance_is_missing_afterwards():
    credits = controller([a_balance("a"), a_balance("b")])
    credits.delete(DeleteBalances("billing", ("a",)))
    assert credits.read(ReadBalances("billing", ("a", "b"))) == Missing(("a",))
