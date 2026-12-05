from unittest.mock import Mock

from app.modules.relay.application.controller import RelayController
from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.services.dispatch_service import DispatchService
from app.modules.relay.application.services.sending_service import SendingService
from app.modules.relay.domain.delivery import PENDING
from tests.fakes.clock import FakeClock
from tests.fakes.relay import FakeCallbacks, FakeCallbackTokens, FakePeers, FakeQueue, Queued
from tests.modules.relay.builders import NOW, a_job, a_peer

PEERS = (
    a_peer(),
    a_peer("billing", accepts={}),
    a_peer("crm", accepts={"refund": ("jobs", ("billing",))}),
)
"""`shop` takes `refund` from `billing`, and so does `crm`; `billing` takes nothing."""


def controller(
    peers=PEERS, records=(), queue=None, outcomes=None, now=NOW, tokens=None, callbacks=None, clock=None, unreadable=(), **settings
):
    """`queue`, when given, is a `FakeQueue` to share between calls; otherwise one holding `records`, with `settings`
    (`down`, `short`, the caps, `queued`, ...). `clock`, when given, is used instead of one stopped at `now`; reading a peer
    named in `unreadable` fails. Unless
    `settings` say otherwise, `due` passes over the disabled peers, as the database does."""
    if queue is None:
        settings.setdefault("disabled", {peer.name for peer in peers if peer.disabled})
        queue = FakeQueue(records, **settings)
    outcomes = outcomes if outcomes is not None else Mock(spec=Outcomes)
    tokens = tokens if tokens is not None else FakeCallbackTokens()
    callbacks = callbacks if callbacks is not None else FakeCallbacks()
    clock = clock if clock is not None else FakeClock(now)
    return RelayController(
        SendingService(FakePeers(peers, unreadable), queue, outcomes, clock),
        DispatchService(FakePeers(peers, unreadable), queue, tokens, callbacks, outcomes, clock),
    )


def queued(number=1, status=PENDING, attempts=0, due_at=None, lease=None, **job):
    """A job of `a_job(number, **job)` in the queue, with `status`, `attempts`, its retry time and its lease."""
    return Queued(a_job(number, **job), status, attempts, due_at, lease)
