from app.modules.credits.application.controller import CreditsController
from app.modules.credits.application.services.balance_service import BalanceService
from app.modules.credits.domain.published import MOST_BALANCES
from tests.fakes.clock import FakeClock
from tests.fakes.credits import FakeBalances
from tests.modules.credits.builders import NOW, NOW_MICRO


def billing_s(*balances, ceiling=MOST_BALANCES, down=False):
    """The balances, each held by `billing`, last refilled now."""
    return FakeBalances([("billing", balance) for balance in balances], NOW_MICRO, ceiling, down)


def controller(balances=(), now=NOW, down=False, ceiling=MOST_BALANCES):
    """`balances` are `billing`'s, or a `FakeBalances` to share between calls made at different times."""
    fake = balances if isinstance(balances, FakeBalances) else billing_s(*balances, ceiling=ceiling, down=down)
    return CreditsController(BalanceService(fake, FakeClock(now)))
