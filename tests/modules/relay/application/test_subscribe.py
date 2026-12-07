"""Use case: an app subscribes to events other apps publish, each at one of its own endpoints."""

import pytest

from app.modules.relay.contract import Refused, Rejected, Subscribe, Subscribed, Unknown, Unreachable
from app.modules.relay.domain.delivery import Subscription
from tests.fakes.relay import FakeSubscriptions
from tests.modules.relay.application.helpers import controller
from tests.modules.relay.builders import NOW_S, a_peer

BILLING = a_peer("billing", accepts={}, publishes={"invoice-paid": ("shop", "crm"), "refunded": ("crm",)})
CRM = a_peer("crm", accepts={}, publishes={"deal-won": ("shop",)})
PEERS = (a_peer(), BILLING, CRM)
"""`shop` may hear `billing.invoice-paid` and `crm.deal-won`, not `billing.refunded`."""
SHOP_DISABLED = (a_peer(disabled=True), BILLING, CRM)
SHOP_CUT_OFF = (a_peer(cut_off=NOW_S), BILLING, CRM)
EVENT_RULE = "An event is written <publisher>.<event>: an app's name, a dot, then the event's name."
COUNT_RULE = "Name 1 to 100 events at a time."
ENDPOINT_RULE = "The endpoint is not one the app's definition declares."
TOO_MANY = "An app has at most 200 subscriptions."
PAID = Subscription("billing", "invoice-paid", "shop", "jobs")


def others(count):
    """`count` subscriptions of `shop` to events of `crm`."""
    return [Subscription("crm", f"e{number}", "shop", "jobs") for number in range(count)]


def subscribe(*events, endpoint="jobs", **fields):
    return Subscribe("shop", events or ("billing.invoice-paid",), endpoint, **fields)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(), subscribe(), Subscribed(), id="subscribed to an event that lists the app"),
        pytest.param(dict(subscribed=[PAID]), subscribe(), Subscribed(), id="again with the same endpoint changes nothing"),
        pytest.param(dict(subscribed=[PAID]), subscribe(endpoint="billing"), Subscribed(), id="again with another endpoint moves it"),
        pytest.param(dict(), subscribe("billing.invoice-paid", "crm.deal-won"), Subscribed(), id="a list of events subscribes each"),
        pytest.param(dict(), subscribe("billing.invoice-paid", "billing.refunded"), Unknown(), id="or none"),
        pytest.param(dict(), subscribe("billing.refunded"), Unknown(), id="an event the publisher does not list the app for"),
        pytest.param(dict(), subscribe("billing.shipped"), Unknown(), id="an event the publisher does not declare"),
        pytest.param(dict(), subscribe("nobody.invoice-paid"), Unknown(), id="a publisher that does not exist"),
        pytest.param(dict(), subscribe(endpoint="nowhere"), Rejected(ENDPOINT_RULE), id="an endpoint the app did not declare"),
        pytest.param(dict(), subscribe("invoice-paid"), Rejected(EVENT_RULE), id="an event not written publisher.event"),
        pytest.param(dict(), subscribe(*(f"billing.e{n}" for n in range(101))), Rejected(COUNT_RULE), id="101 events"),
        pytest.param(dict(subscriptions=FakeSubscriptions(others(199))), subscribe(), Subscribed(), id="the 200th subscription"),
        pytest.param(dict(subscriptions=FakeSubscriptions(others(200))), subscribe(), Rejected(TOO_MANY), id="the 201st subscription"),
        pytest.param(
            dict(subscriptions=FakeSubscriptions([*others(199), PAID])),
            subscribe(endpoint="billing"),
            Subscribed(),
            id="moving one of 200 adds none",
        ),
        pytest.param(
            dict(subscriptions=FakeSubscriptions(others(199))),
            subscribe("billing.invoice-paid", "crm.deal-won"),
            Rejected(TOO_MANY),
            id="two more past 199",
        ),
        pytest.param(dict(peers=SHOP_DISABLED), subscribe(), Refused(), id="a disabled caller"),
        pytest.param(dict(peers=SHOP_CUT_OFF), subscribe(issued_at=NOW_S), Refused(), id="a caller cut off"),
        pytest.param(dict(peers=(BILLING, CRM)), subscribe(), Refused(), id="a caller that is gone"),
        pytest.param(dict(subscriptions=FakeSubscriptions(down=True)), subscribe(), Unreachable(), id="the database is down"),
        pytest.param(dict(unreadable={"billing"}), subscribe(), Unreachable(), id="the publisher cannot be read"),
    ],
)
def test_subscribe(given, when, then):
    assert controller(**({"peers": PEERS} | given)).subscribe(when) == then


def test_subscribing_again_with_another_endpoint_moves_the_one_subscription():
    held = FakeSubscriptions([PAID])
    controller(peers=PEERS, subscriptions=held).subscribe(subscribe(endpoint="billing"))
    assert held.held == {("shop", "billing", "invoice-paid"): "billing"}


def test_a_list_with_one_unknown_event_subscribes_none():
    held = FakeSubscriptions()
    controller(peers=PEERS, subscriptions=held).subscribe(subscribe("crm.deal-won", "billing.refunded"))
    assert held.held == {}


def test_a_list_past_the_cap_subscribes_none():
    held = FakeSubscriptions(others(199))
    controller(peers=PEERS, subscriptions=held).subscribe(subscribe("billing.invoice-paid", "crm.deal-won"))
    assert len(held.held) == 199


def test_a_list_subscribes_each_at_the_one_endpoint():
    held = FakeSubscriptions()
    controller(peers=PEERS, subscriptions=held).subscribe(subscribe("billing.invoice-paid", "crm.deal-won", "billing.invoice-paid"))
    assert held.held == {("shop", "billing", "invoice-paid"): "jobs", ("shop", "crm", "deal-won"): "jobs"}
