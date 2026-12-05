"""Use case: an app unsubscribes from events; what was not subscribed is unsubscribed already."""

import pytest

from app.modules.relay.contract import Refused, Rejected, Unreachable, Unsubscribe, Unsubscribed
from app.modules.relay.domain.delivery import Subscription
from tests.fakes.relay import FakeSubscriptions
from tests.modules.relay.application.helpers import controller
from tests.modules.relay.builders import NOW_S, a_peer

PAID = Subscription("billing", "invoice-paid", "shop", "jobs")
WON = Subscription("crm", "deal-won", "shop", "jobs")
EVENT_RULE = "An event is written <publisher>.<event>: an app's name, a dot, then the event's name."
COUNT_RULE = "Name 1 to 100 events at a time."


def unsubscribe(*events, **fields):
    return Unsubscribe("shop", events or ("billing.invoice-paid",), **fields)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(subscribed=[PAID, WON]), unsubscribe(), Unsubscribed(), id="removed"),
        pytest.param(dict(), unsubscribe(), Unsubscribed(), id="one that was never there is unsubscribed too"),
        pytest.param(dict(subscribed=[PAID]), unsubscribe("nobody.gone"), Unsubscribed(), id="of a publisher that is gone"),
        pytest.param(dict(), unsubscribe("invoice-paid"), Rejected(EVENT_RULE), id="an event not written publisher.event"),
        pytest.param(dict(), unsubscribe(*(f"billing.e{n}" for n in range(101))), Rejected(COUNT_RULE), id="101 events"),
        pytest.param(dict(), Unsubscribe("shop", ()), Rejected(COUNT_RULE), id="no event"),
        pytest.param(dict(peers=(a_peer(disabled=True),)), unsubscribe(), Refused(), id="a disabled caller"),
        pytest.param(dict(peers=(a_peer(cut_off=NOW_S),)), unsubscribe(issued_at=NOW_S), Refused(), id="a caller cut off"),
        pytest.param(dict(subscriptions=FakeSubscriptions([PAID], down=True)), unsubscribe(), Unreachable(), id="the database is down"),
    ],
)
def test_unsubscribe(given, when, then):
    assert controller(**given).unsubscribe(when) == then


def test_only_the_events_named_are_removed_and_only_the_caller_s():
    theirs = Subscription("billing", "invoice-paid", "crm", "jobs")
    held = FakeSubscriptions([PAID, WON, theirs])
    controller(subscriptions=held).unsubscribe(unsubscribe("billing.invoice-paid"))
    assert held.held == {("shop", "crm", "deal-won"): "jobs", ("crm", "billing", "invoice-paid"): "jobs"}
