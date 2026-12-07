"""Use case: an app cancels deliveries it sent that still wait."""

from unittest.mock import Mock

import pytest

from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.ports.queue import Lines
from app.modules.relay.contract import CancelDeliveries, Cancelled, Rejected, Unreachable
from app.modules.relay.domain.delivery import CANCELLED, DELIVERED, DELIVERING, EXPIRED, FAILED
from tests.fakes.relay import FakeQueue
from tests.modules.relay.application.helpers import controller
from tests.modules.relay.builders import a_record, an_id, records

ROWS = [
    a_record(1),
    a_record(2, status=DELIVERING, attempts=1),
    a_record(3, status=DELIVERED, attempts=1, http_status=204),
    a_record(4, status=FAILED, attempts=6),
    a_record(5, status=EXPIRED),
    a_record(6, status=CANCELLED),
    a_record(7, sender="crm"),
]


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(records=ROWS), CancelDeliveries("billing", (an_id(1),)), Cancelled((an_id(1),)), id="a pending one is cancelled"),
        pytest.param(dict(records=ROWS), CancelDeliveries("billing", (an_id(2),)), Cancelled(()), id="one in flight is not"),
        pytest.param(
            dict(records=ROWS), CancelDeliveries("billing", tuple(an_id(i) for i in (3, 4, 5, 6))), Cancelled(()), id="final ones are not"
        ),
        pytest.param(dict(records=ROWS), CancelDeliveries("billing", (an_id(9),)), Cancelled(()), id="an unknown one is not"),
        pytest.param(dict(records=ROWS), CancelDeliveries("billing", (an_id(7),)), Cancelled(()), id="another sender's is not"),
        pytest.param(
            dict(records=ROWS),
            CancelDeliveries("billing", tuple(an_id(i) for i in range(1, 10))),
            Cancelled((an_id(1),)),
            id="from a list, only the pending ones are",
        ),
        pytest.param(
            dict(),
            CancelDeliveries("billing", tuple(an_id(i) for i in range(101))),
            Rejected("Name 1 to 100 deliveries at a time."),
            id="101 IDs",
        ),
        pytest.param(dict(down=True), CancelDeliveries("billing", (an_id(1),)), Unreachable(), id="the database is down"),
    ],
)
def test_cancel_deliveries(given, when, then):
    assert controller(**given).cancel(when) == then


def test_a_cancelled_delivery_has_one_line_kept_for_a_dispatcher_and_the_request_writes_none():
    queue, outcomes = FakeQueue(ROWS), Mock(spec=Outcomes)
    relay = controller(queue=queue, outcomes=outcomes)
    relay.cancel(CancelDeliveries("billing", tuple(an_id(i) for i in range(1, 8))))
    relay.cancel(CancelDeliveries("billing", (an_id(1),)))
    assert outcomes.mock_calls == []
    assert queue.lines(100) == Lines((a_record(1, status=CANCELLED),), ())
    assert queue.lines(100) == Lines((), ())


def test_every_delivery_a_cancel_stops_has_a_line_kept_and_the_request_waits_on_no_log_server():
    """The cancel answers once its change is written: its lines are the dispatcher's to write, however many."""
    queue, outcomes = FakeQueue(records(100)), Mock(spec=Outcomes)
    answer = controller(queue=queue, outcomes=outcomes).cancel(CancelDeliveries("billing", tuple(an_id(i) for i in range(1, 101))))
    assert (len(answer.ids), outcomes.mock_calls) == (100, [])
    assert queue.lines(100) == Lines(tuple(a_record(i, status=CANCELLED) for i in range(1, 101)), ())


def test_a_cancel_that_stops_nothing_keeps_no_line():
    queue, outcomes = FakeQueue(ROWS), Mock(spec=Outcomes)
    controller(queue=queue, outcomes=outcomes).cancel(CancelDeliveries("billing", (an_id(2), an_id(3))))
    assert (outcomes.mock_calls, queue.lines(100)) == ([], Lines((), ()))
