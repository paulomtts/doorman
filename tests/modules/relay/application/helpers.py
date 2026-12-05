from unittest.mock import Mock

from app.modules.relay.application.controller import RelayController
from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.services.sending_service import SendingService
from tests.fakes.clock import FakeClock
from tests.fakes.relay import FakePeers, FakeQueue
from tests.modules.relay.builders import NOW, a_peer

PEERS = (
    a_peer(),
    a_peer("billing", accepts={}),
    a_peer("crm", accepts={"refund": ("jobs", ("billing",))}),
)
"""`shop` takes `refund` from `billing`, and so does `crm`; `billing` takes nothing."""


def controller(peers=PEERS, records=(), queue=None, outcomes=None, now=NOW, **settings):
    """`queue`, when given, is a `FakeQueue` to share between calls; otherwise one holding `records`, with `settings`
    (`down`, `short`, the caps)."""
    queue = queue if queue is not None else FakeQueue(records, **settings)
    outcomes = outcomes if outcomes is not None else Mock(spec=Outcomes)
    return RelayController(SendingService(FakePeers(peers), queue, outcomes, FakeClock(now)))
