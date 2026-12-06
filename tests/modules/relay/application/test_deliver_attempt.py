"""Use case: a dispatcher makes one attempt it claimed and writes what came of it."""

from unittest.mock import Mock

import pytest

from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.contract import Attempt, DeliverAttempt, Delivered, Failed, Lost, Retrying, Unreachable
from app.modules.relay.domain.delivery import DELIVERED, DELIVERING, FAILED, LEASE, PENDING
from tests.fakes.relay import FakeCallbacks, FakeQueue
from tests.modules.relay.application.helpers import controller, queued
from tests.modules.relay.builders import BILLING_URL, NOW_S, an_id

BODY = '{"id":"x","payload":{"order": 42}}'
LIVE = NOW_S + LEASE


def answering(status):
    return FakeCallbacks({BILLING_URL: status})


def in_flight(attempts=1, status=DELIVERING, lease=LIVE):
    return [queued(1, status=status, attempts=attempts, lease=lease)]


def attempt(number=1, lease=LIVE):
    return DeliverAttempt(Attempt(an_id(1), "shop", number, BILLING_URL, "token-for-shop", BODY, lease))


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(queued=in_flight(), callbacks=answering(204)), attempt(), Delivered(), id="a 204 is delivered"),
        pytest.param(dict(queued=in_flight(), callbacks=answering(200)), attempt(), Delivered(), id="a 200 is delivered"),
        pytest.param(dict(queued=in_flight(), callbacks=answering(500)), attempt(), Retrying(), id="a 500 is tried again"),
        pytest.param(dict(queued=in_flight(), callbacks=answering(301)), attempt(), Retrying(), id="a redirect is tried again"),
        pytest.param(dict(queued=in_flight(), callbacks=answering(None)), attempt(), Retrying(), id="no answer is tried again"),
        pytest.param(dict(queued=in_flight(5), callbacks=answering(500)), attempt(5), Retrying(), id="the fifth failure is tried again"),
        pytest.param(dict(queued=in_flight(6), callbacks=answering(500)), attempt(6), Failed(), id="the sixth failure fails"),
        pytest.param(dict(queued=in_flight(6), callbacks=answering(None)), attempt(6), Failed(), id="the sixth without an answer fails"),
        pytest.param(
            dict(queued=in_flight(2), callbacks=answering(204)), attempt(1), Lost(), id="a result after the row was claimed again is lost"
        ),
        pytest.param(
            dict(queued=in_flight(1, status=PENDING, lease=None), callbacks=answering(204)),
            attempt(1),
            Lost(),
            id="a result after the lease was put back is lost",
        ),
        pytest.param(
            dict(queued=in_flight(6, status=FAILED, lease=None), callbacks=answering(204)),
            attempt(6),
            Lost(),
            id="a result after the lost sixth attempt failed is lost",
        ),
        pytest.param(dict(queued=in_flight(), callbacks=answering(204), down=True), attempt(), Unreachable(), id="the database is down"),
        pytest.param(
            dict(queued=in_flight(lease=NOW_S + 15), callbacks=answering(204)),
            attempt(lease=NOW_S + 15),
            Lost(),
            id="an attempt with 15 seconds or less of its lease left is not made",
        ),
        pytest.param(
            dict(queued=in_flight(lease=NOW_S + 16), callbacks=answering(204)),
            attempt(lease=NOW_S + 16),
            Delivered(),
            id="an attempt with more than 15 seconds of its lease left is made",
        ),
    ],
)
def test_deliver_attempt(given, when, then):
    assert controller(**given).deliver(when) == then


def test_the_attempt_is_posted_to_its_url_with_its_token_and_body():
    callbacks = answering(204)
    controller(queued=in_flight(), callbacks=callbacks).deliver(attempt())
    assert callbacks.posts == [(BILLING_URL, "token-for-shop", BODY.encode())]


@pytest.mark.parametrize(
    "answer, number, row, due_at",
    [
        pytest.param(204, 1, (DELIVERED, 1, 204), None, id="delivered, with its status"),
        pytest.param(500, 1, (PENDING, 1, 500), NOW_S + 10, id="pending again in 10 seconds"),
        pytest.param(None, 2, (PENDING, 2, None), NOW_S + 60, id="no answer has no status, and the second waits a minute"),
        pytest.param(503, 6, (FAILED, 6, 503), None, id="failed after the sixth"),
    ],
)
def test_the_result_is_written_on_the_row(answer, number, row, due_at):
    queue = FakeQueue(queued=in_flight(number))
    controller(queue=queue, callbacks=answering(answer)).deliver(attempt(number))
    written = queue.rows[an_id(1)]
    assert ((written.status, written.attempts, written.http_status), queue.due_at[an_id(1)], queue.leases[an_id(1)]) == (row, due_at, None)


@pytest.mark.parametrize(
    "answer, number",
    [
        pytest.param(204, 1, id="a delivery"),
        pytest.param(500, 6, id="a failure"),
    ],
)
def test_a_final_status_is_recorded_once(answer, number):
    queue, outcomes = FakeQueue(queued=in_flight(number)), Mock(spec=Outcomes)
    controller(queue=queue, outcomes=outcomes, callbacks=answering(answer)).deliver(attempt(number))
    outcomes.record.assert_called_once_with(queue.rows[an_id(1)])


def test_a_retry_is_not_recorded():
    outcomes = Mock(spec=Outcomes)
    controller(queued=in_flight(), outcomes=outcomes, callbacks=answering(500)).deliver(attempt())
    outcomes.record.assert_not_called()


def test_a_late_answer_leaves_the_newer_attempt_untouched_and_records_nothing():
    queue, outcomes = FakeQueue(queued=in_flight(2)), Mock(spec=Outcomes)
    before = (queue.rows[an_id(1)], queue.due_at[an_id(1)], queue.leases[an_id(1)])
    controller(queue=queue, outcomes=outcomes, callbacks=answering(204)).deliver(attempt(1))
    assert (queue.rows[an_id(1)], queue.due_at[an_id(1)], queue.leases[an_id(1)]) == before
    outcomes.record.assert_not_called()


def test_an_attempt_too_close_to_the_end_of_its_lease_posts_nothing_and_writes_nothing():
    queue, callbacks, outcomes = FakeQueue(queued=in_flight(lease=NOW_S + 10)), answering(204), Mock(spec=Outcomes)
    before = (queue.rows[an_id(1)], queue.due_at[an_id(1)], queue.leases[an_id(1)])
    controller(queue=queue, outcomes=outcomes, callbacks=callbacks).deliver(attempt(lease=NOW_S + 10))
    assert (callbacks.posts, (queue.rows[an_id(1)], queue.due_at[an_id(1)], queue.leases[an_id(1)])) == ([], before)
    outcomes.record.assert_not_called()
