from dataclasses import replace
from unittest.mock import Mock

from app.kernel.logic.refill import MICRO
from app.kernel.refill import STEADY, Refill
from app.modules.relay.application.controller import RelayController
from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.services.dispatch_service import DispatchService
from app.modules.relay.application.services.sending_service import SendingService
from app.modules.relay.application.services.subscription_service import SubscriptionService
from app.modules.relay.domain.delivery import JOB, PENDING
from tests.fakes.clock import FakeClock
from tests.fakes.relay import FakeCallbacks, FakeCallbackTokens, FakePeers, FakeQueue, FakeSubscriptions, Queued
from tests.modules.relay.builders import NOW, NOW_S, a_job, a_peer

PEERS = (
    a_peer(),
    a_peer("billing", accepts={}),
    a_peer("crm", accepts={"refund": ("jobs", ("billing",))}),
)
"""`shop` takes `refund` from `billing`, and so does `crm`; `billing` takes nothing."""
EVERY_30_S = Refill(STEADY, 1, 30)
"""One credit every 30 seconds."""


def controller(
    peers=PEERS,
    records=(),
    queue=None,
    outcomes=None,
    now=NOW,
    tokens=None,
    callbacks=None,
    clock=None,
    unreadable=(),
    broken=(),
    subscribed=(),
    subscriptions=None,
    **settings,
):
    """`queue`, when given, is a `FakeQueue` to share between calls; otherwise one holding `records`, with `settings`
    (`down`, `credits`, the caps, `queued`, ...). `subscriptions`, when given, is a `FakeSubscriptions` to share;
    otherwise one holding the `Subscription`s in `subscribed`. `clock`, when given, is used instead of one stopped at
    `now`; reading a peer named in `unreadable` fails, and one named in `broken` raises a `RuntimeError`. Unless
    `settings` say otherwise, `due` passes over the disabled peers, as the database does."""
    if queue is None:
        settings.setdefault("disabled", {peer.name for peer in peers if peer.disabled})
        queue = FakeQueue(records, **settings)
    outcomes = outcomes if outcomes is not None else Mock(spec=Outcomes)
    tokens = tokens if tokens is not None else FakeCallbackTokens()
    callbacks = callbacks if callbacks is not None else FakeCallbacks()
    clock = clock if clock is not None else FakeClock(now)
    subscriptions = subscriptions if subscriptions is not None else FakeSubscriptions(subscribed)
    return RelayController(
        SendingService(FakePeers(peers, unreadable), queue, subscriptions, outcomes, clock),
        DispatchService(FakePeers(peers, unreadable, broken), queue, subscriptions, tokens, callbacks, outcomes, clock),
        SubscriptionService(FakePeers(peers, unreadable), subscriptions),
    )


def queued(number=1, status=PENDING, attempts=0, due_at=None, lease=None, kind=JOB, spent=None, publication=None, **job):
    """A delivery of `a_job(number, **job)`, of `kind`, in the queue, with `status`, `attempts`, its retry time and its
    lease, what it spent of its sender's balances, and its publication; an `event` one is a copy whose sender is the
    publisher and whose name is the event."""
    return Queued(replace(a_job(number, **job), kind=kind), status, attempts, due_at, lease, spent, publication)


def balance(amount, capacity=10, refill=Refill()):
    """A balance as the fake queue holds it, last refilled now: by default one that never refills."""
    return [amount, capacity, refill, NOW_S * MICRO]
