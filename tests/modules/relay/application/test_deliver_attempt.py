"""Use case: a dispatcher makes one attempt it claimed and writes what came of it. Just before the post it reads again
whether the delivery is still allowed: one that is not is not posted."""

from unittest.mock import Mock

import pytest

from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.contract import (
    Attempt,
    ClaimDeliveries,
    Claimed,
    DeliverAttempt,
    Delivered,
    Failed,
    Lost,
    Retrying,
    Unreachable,
    Withheld,
)
from app.modules.relay.domain.delivery import CANCELLED, DELIVERED, DELIVERING, EVENT, FAILED, JOB, LEASE, PENDING, Subscription
from tests.fakes.relay import FakeCallbacks, FakeQueue, FakeSubscriptions
from tests.modules.relay.application.helpers import PEERS, balance, controller, queued
from tests.modules.relay.builders import BILLING_URL, JOBS_URL, NOW_S, SHOP_ACCEPTS, SHOP_ENDPOINTS, a_peer, an_id

BODY = '{"id":"x","payload":{"order": 42}}'
LIVE = NOW_S + LEASE
BILLING_DISABLED = (PEERS[0], a_peer("billing", disabled=True, accepts={}), PEERS[2])
BILLING_GONE = (PEERS[0], PEERS[2])
SHOP_DISABLED = (a_peer(disabled=True), *PEERS[1:])
SHOP_GONE = PEERS[1:]
SHOP_TAKES_NO_REFUND_FROM_BILLING = (a_peer(accepts={**SHOP_ACCEPTS, "refund": ("billing", ())}), *PEERS[1:])
SHOP_TAKES_NO_REFUND = (a_peer(accepts={"print-label": ("jobs", ())}), *PEERS[1:])
SHOP_ENDPOINT_GONE = (a_peer(endpoints={"jobs": SHOP_ENDPOINTS["jobs"]}), *PEERS[1:])
SHOP_ENDPOINT_MOVED = (a_peer(endpoints={**SHOP_ENDPOINTS, "billing": ("https://shop.example/hooks/moved", "hooks")}), *PEERS[1:])
SHOP_TAKES_REFUND_ELSEWHERE = (a_peer(accepts={**SHOP_ACCEPTS, "refund": ("jobs", ("billing",))}), *PEERS[1:])
BILLING_PUBLISHES = (PEERS[0], a_peer("billing", accepts={}, publishes={"refund": ("shop",)}), PEERS[2])
"""`billing` also publishes an event `refund` and lets `shop` hear it."""
BILLING_STOPS_LISTING = (PEERS[0], a_peer("billing", accepts={}, publishes={"refund": ("crm",)}), PEERS[2])
BILLING_STOPS_PUBLISHING = PEERS
HEARD = Subscription("billing", "refund", "shop", "billing")
"""`shop` hears `billing.refund` at its endpoint `billing`."""
HEARD_ELSEWHERE = Subscription("billing", "refund", "shop", "jobs")
HOOKS = ("shop", "hooks")


def answering(status):
    return FakeCallbacks({BILLING_URL: status})


def in_flight(attempts=1, status=DELIVERING, lease=LIVE):
    return [queued(1, status=status, attempts=attempts, lease=lease)]


def attempt(number=1, lease=LIVE, kind=JOB):
    return DeliverAttempt(Attempt(an_id(1), "shop", number, BILLING_URL, "token-for-shop", BODY, lease, kind, "billing", "refund"))


def copy_in_flight():
    return [queued(1, status=DELIVERING, attempts=1, lease=LIVE, kind=EVENT)]


def no_longer(peers, **given):
    """A job in flight on its first attempt, the apps as they stand by the time it is to be posted."""
    return dict(queued=in_flight(), callbacks=answering(204), peers=peers, **given)


def copy_no_longer(peers, subscribed):
    """An event's copy in flight on its first attempt, the apps and the subscriptions as they stand by then."""
    return dict(queued=copy_in_flight(), callbacks=answering(204), peers=peers, subscribed=subscribed)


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
        pytest.param(no_longer(BILLING_DISABLED), attempt(), Withheld(), id="the sender was disabled since the claim"),
        pytest.param(no_longer(BILLING_GONE), attempt(), Withheld(), id="the sender is gone since the claim"),
        pytest.param(no_longer(SHOP_DISABLED), attempt(), Withheld(), id="the receiver was disabled since the claim"),
        pytest.param(no_longer(SHOP_GONE), attempt(), Withheld(), id="the receiver is gone since the claim"),
        pytest.param(
            no_longer(SHOP_TAKES_NO_REFUND_FROM_BILLING), attempt(), Withheld(), id="the receiver no longer takes it from the sender"
        ),
        pytest.param(no_longer(SHOP_TAKES_NO_REFUND), attempt(), Withheld(), id="the receiver no longer takes the job"),
        pytest.param(no_longer(SHOP_ENDPOINT_GONE), attempt(), Withheld(), id="the endpoint is no longer declared"),
        pytest.param(no_longer(SHOP_ENDPOINT_MOVED), attempt(), Withheld(), id="the endpoint's address changed since the claim"),
        pytest.param(no_longer(SHOP_TAKES_REFUND_ELSEWHERE), attempt(), Withheld(), id="the job now goes to another endpoint"),
        pytest.param(
            copy_no_longer(BILLING_PUBLISHES, [HEARD]), attempt(kind=EVENT), Delivered(), id="an event's copy that still has consent"
        ),
        pytest.param(copy_no_longer(BILLING_PUBLISHES, []), attempt(kind=EVENT), Withheld(), id="the subscription was removed"),
        pytest.param(
            copy_no_longer(BILLING_PUBLISHES, [HEARD_ELSEWHERE]),
            attempt(kind=EVENT),
            Withheld(),
            id="the subscription moved to another endpoint",
        ),
        pytest.param(
            copy_no_longer(BILLING_STOPS_LISTING, [HEARD]),
            attempt(kind=EVENT),
            Withheld(),
            id="the publisher no longer lists the subscriber",
        ),
        pytest.param(
            copy_no_longer(BILLING_STOPS_PUBLISHING, [HEARD]),
            attempt(kind=EVENT),
            Withheld(),
            id="the publisher no longer declares the event",
        ),
        pytest.param(
            dict(queued=in_flight(2), callbacks=answering(204), peers=BILLING_DISABLED),
            attempt(1),
            Lost(),
            id="no longer allowed, and the row was claimed again meanwhile",
        ),
        pytest.param(no_longer(PEERS, unreadable={"billing"}), attempt(), Unreachable(), id="the sender cannot be read"),
        pytest.param(no_longer(PEERS, unreadable={"shop"}), attempt(), Unreachable(), id="the receiver cannot be read"),
        pytest.param(
            dict(queued=in_flight(lease=NOW_S + 10), callbacks=answering(204), peers=BILLING_DISABLED),
            attempt(lease=NOW_S + 10),
            Withheld(),
            id="no longer allowed with its lease nearly out is put back, not left to its lease",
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


NOT_ALLOWED = [
    pytest.param(dict(peers=BILLING_DISABLED), id="the sender was disabled"),
    pytest.param(dict(peers=SHOP_DISABLED), id="the receiver was disabled"),
    pytest.param(dict(peers=SHOP_TAKES_NO_REFUND_FROM_BILLING), id="consent was withdrawn"),
    pytest.param(dict(peers=SHOP_ENDPOINT_MOVED), id="the address changed"),
]


@pytest.mark.parametrize("given", NOT_ALLOWED)
@pytest.mark.parametrize("number", [1, 6])
def test_a_delivery_no_longer_allowed_is_not_posted_and_waits_again_with_the_attempt_not_counted(given, number):
    """Read just before the post, not kept from the claim: nothing is posted, the delivery is pending and due at
    once, and its attempts are what they were before this one. Nothing became final, so no line is written."""
    queue, callbacks, outcomes = FakeQueue(queued=in_flight(number)), answering(204), Mock(spec=Outcomes)
    assert controller(queue=queue, callbacks=callbacks, outcomes=outcomes, **given).deliver(attempt(number)) == Withheld()
    put_back = queue.rows[an_id(1)]
    assert callbacks.posts == []
    assert (put_back.status, put_back.attempts, queue.due_at[an_id(1)], queue.leases[an_id(1)]) == (PENDING, number - 1, NOW_S, None)
    assert outcomes.mock_calls == []


def test_an_event_s_copy_whose_subscription_was_removed_since_the_claim_is_not_posted():
    queue, callbacks = FakeQueue(queued=copy_in_flight()), answering(204)
    assert controller(queue=queue, callbacks=callbacks, peers=BILLING_PUBLISHES).deliver(attempt(kind=EVENT)) == Withheld()
    assert (callbacks.posts, queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == ([], PENDING, 0)


def unread_copy(**unread):
    """An event's copy in flight, with consent, and a relay that cannot read part of what says so."""
    queue, callbacks = FakeQueue(queued=copy_in_flight()), answering(204)
    return queue, callbacks, controller(queue=queue, callbacks=callbacks, peers=BILLING_PUBLISHES, **unread)


def standing(queue):
    return queue.rows[an_id(1)], queue.due_at[an_id(1)], queue.leases[an_id(1)]


@pytest.mark.parametrize(
    "unread",
    [
        pytest.param(dict(unreadable={"billing"}), id="the sender cannot be read"),
        pytest.param(dict(unreadable={"shop"}), id="the receiver cannot be read"),
        pytest.param(dict(subscriptions=FakeSubscriptions([HEARD], down=True)), id="the subscription cannot be read"),
    ],
)
def test_when_it_cannot_be_read_whether_the_delivery_is_still_allowed_nothing_is_posted_or_written(unread):
    """The attempt is left to its lease, and counts."""
    queue, callbacks, relay = unread_copy(**unread)
    before = standing(queue)
    assert (relay.deliver(attempt(kind=EVENT)), callbacks.posts, standing(queue)) == (Unreachable(), [], before)


def test_a_stored_definition_that_cannot_be_read_before_the_post_posts_nothing_and_writes_nothing():
    queue, callbacks, relay = unread_copy(broken={"billing"})
    before = standing(queue)
    with pytest.raises(RuntimeError):
        relay.deliver(attempt(kind=EVENT))
    assert (callbacks.posts, standing(queue)) == ([], before)


def test_a_delivery_that_cannot_be_put_back_is_not_posted_and_is_left_to_its_lease():
    queue, callbacks = FakeQueue(queued=in_flight(), failing={"release"}), answering(204)
    assert controller(queue=queue, callbacks=callbacks, peers=BILLING_DISABLED).deliver(attempt()) == Unreachable()
    assert (callbacks.posts, queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == ([], DELIVERING, 1)


def claimed_then(peers, **given):
    """A delivery claimed while it was allowed, and the relay as the apps stand by the time it is to be posted."""
    queue, callbacks = FakeQueue(queued=[queued(1, spent={"labels": 2})], **given), answering(204)
    (claimed,) = controller(queue=queue).claim(ClaimDeliveries(20)).attempts
    outcomes = Mock(spec=Outcomes)
    return queue, callbacks, outcomes, claimed, controller(queue=queue, callbacks=callbacks, outcomes=outcomes, peers=peers)


def test_consent_withdrawn_between_the_claim_and_the_post_stops_the_post_and_the_next_claim_cancels_and_refunds():
    labels = ("billing", "labels")
    queue, callbacks, outcomes, claimed, relay = claimed_then(SHOP_TAKES_NO_REFUND_FROM_BILLING, credits={labels: balance(3)})
    assert relay.deliver(DeliverAttempt(claimed)) == Withheld()
    assert (callbacks.posts, queue.rows[an_id(1)].status, queue.credits[labels][0]) == ([], PENDING, 3)
    assert relay.claim(ClaimDeliveries(20)) == Claimed(())
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts, queue.credits[labels][0]) == (CANCELLED, 0, 5)
    outcomes.records.assert_called_once_with((queue.rows[an_id(1)],))


def test_a_delivery_withheld_is_delivered_as_the_same_attempt_once_consent_is_back():
    queue, callbacks, _, claimed, relay = claimed_then(SHOP_TAKES_NO_REFUND_FROM_BILLING)
    assert relay.deliver(DeliverAttempt(claimed)) == Withheld()
    again = controller(queue=queue, callbacks=callbacks)
    (retaken,) = again.claim(ClaimDeliveries(20)).attempts
    assert (retaken.number, retaken.id) == (1, claimed.id)
    assert again.deliver(DeliverAttempt(retaken)) == Delivered()
    assert (len(callbacks.posts), queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == (1, DELIVERED, 1)


def test_an_attempt_already_withheld_writes_nothing_a_second_time():
    """The withheld attempt wrote its one result and is done; a second write by it changes nothing."""
    queue, callbacks, _, claimed, relay = claimed_then(SHOP_TAKES_NO_REFUND_FROM_BILLING)
    assert relay.deliver(DeliverAttempt(claimed)) == Withheld()
    assert relay.deliver(DeliverAttempt(claimed)) == Lost()
    assert (callbacks.posts, queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == ([], PENDING, 0)


def test_a_pace_credit_taken_for_an_attempt_that_is_withheld_stays_spent():
    queue, callbacks, _, claimed, relay = claimed_then(SHOP_DISABLED, credits={HOOKS: balance(1)})
    assert queue.credits[HOOKS][0] == 0
    assert relay.deliver(DeliverAttempt(claimed)) == Withheld()
    assert (callbacks.posts, queue.credits[HOOKS][0]) == ([], 0)


def test_a_delivery_withheld_for_a_disabled_receiver_waits_and_is_not_cancelled():
    queue, callbacks, outcomes, claimed, relay = claimed_then(SHOP_DISABLED)
    assert relay.deliver(DeliverAttempt(claimed)) == Withheld()
    assert relay.claim(ClaimDeliveries(20)) == Claimed(())
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts, outcomes.mock_calls) == (PENDING, 0, [])


def test_an_attempt_goes_only_to_the_address_read_just_before_the_post():
    callbacks = FakeCallbacks({BILLING_URL: 204, JOBS_URL: 204})
    relay = controller(queued=in_flight(), callbacks=callbacks, peers=SHOP_TAKES_REFUND_ELSEWHERE)
    assert (relay.deliver(attempt()), callbacks.posts) == (Withheld(), [])
