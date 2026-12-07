"""Use case: an app lists its own subscriptions."""

import pytest

from app.modules.relay.contract import ListSubscriptions, SubscriptionsListed, SubscriptionView, Unreachable
from app.modules.relay.domain.delivery import Subscription
from tests.fakes.relay import FakeSubscriptions
from tests.modules.relay.application.helpers import controller

HELD = [
    Subscription("crm", "deal-won", "shop", "billing"),
    Subscription("billing", "invoice-paid", "crm", "jobs"),
    Subscription("billing", "invoice-paid", "shop", "jobs"),
]


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(subscribed=HELD),
            ListSubscriptions("shop"),
            SubscriptionsListed((SubscriptionView("billing.invoice-paid", "jobs"), SubscriptionView("crm.deal-won", "billing"))),
            id="the app's own only",
        ),
        pytest.param(dict(subscribed=HELD), ListSubscriptions("desk"), SubscriptionsListed(()), id="none"),
        pytest.param(dict(subscriptions=FakeSubscriptions(HELD, down=True)), ListSubscriptions("shop"), Unreachable(), id="unreachable"),
    ],
)
def test_list_subscriptions(given, when, then):
    assert controller(**given).subscriptions(when) == then
