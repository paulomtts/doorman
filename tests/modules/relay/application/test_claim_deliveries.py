"""Use case: a dispatcher claims the deliveries that are due, for as many attempts as it has room for."""

import json
from unittest.mock import Mock

import pytest

from app.kernel.refill import STEADY, Refill
from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.contract import Attempt, ClaimDeliveries, Claimed, DeliverAttempt, Delivered, Unreachable
from app.modules.relay.domain.delivery import CANCELLED, DELIVERING, EVENT, FAILED, JOB, LEASE, PENDING, Subscription
from tests.fakes.clock import FakeClock
from tests.fakes.relay import FakeCallbacks, FakeCallbackTokens, FakeQueue
from tests.modules.relay.application.helpers import EVERY_30_S, PEERS, balance, controller, queued
from tests.modules.relay.builders import BILLING_URL, JOBS_URL, NOW, NOW_S, SHOP_ACCEPTS, SHOP_ENDPOINTS, a_peer, an_id

PAYLOAD = '{"order": 42}'
BILLING_DISABLED = (PEERS[0], a_peer("billing", disabled=True, accepts={}), PEERS[2])
SHOP_DISABLED = (a_peer(disabled=True), *PEERS[1:])
SHOP_TAKES_NO_REFUND_FROM_BILLING = (a_peer(accepts={**SHOP_ACCEPTS, "refund": ("billing", ())}), *PEERS[1:])
SHOP_ENDPOINT_GONE = (a_peer(endpoints={"jobs": SHOP_ENDPOINTS["jobs"]}), *PEERS[1:])
LIVE = NOW_S + 30
"""A lease still running."""
DESK = a_peer("desk", accepts={"refund": ("jobs", ("billing",))})
WITH_DESK = (*PEERS, DESK)
"""`desk` takes `refund` from `billing` too."""
BILLING_PUBLISHES = (PEERS[0], a_peer("billing", accepts={}, publishes={"refund": ("shop",)}), PEERS[2])
"""`billing` also publishes an event `refund` and lets `shop` hear it."""
BILLING_STOPS_LISTING = (PEERS[0], a_peer("billing", accepts={}, publishes={"refund": ("crm",)}), PEERS[2])
HEARD = Subscription("billing", "refund", "shop", "jobs")
"""`shop` hears `billing.refund` at its endpoint `jobs`, not at `billing`, where it takes the job `refund`."""
HEARD_PACED = Subscription("billing", "refund", "shop", "billing")
"""`shop` hears `billing.refund` at its endpoint `billing`, paced by `hooks`."""


def body(number, attempt=1, payload=PAYLOAD, kind="job"):
    return f'{{"id":"{an_id(number)}","kind":"{kind}","sender":"billing","name":"refund","payload":{payload},"attempt":{attempt}}}'


def copy_attempt(number):
    """The first attempt of an event's copy, to `shop`'s endpoint `jobs`."""
    return Attempt(
        an_id(number), "shop", 1, JOBS_URL, "token-for-shop", body(number, kind=EVENT), NOW_S + LEASE, EVENT, "billing", "refund"
    )


def attempt(number, attempt=1, receiver="shop", claimed_at=NOW_S):
    url = BILLING_URL if receiver == "shop" else JOBS_URL
    return Attempt(
        an_id(number), receiver, attempt, url, f"token-for-{receiver}", body(number, attempt), claimed_at + LEASE, JOB, "billing", "refund"
    )


def shop(*numbers, **fields):
    return [queued(number, **fields) for number in numbers]


def crm(*numbers, **fields):
    return [queued(number, receiver="crm", **fields) for number in numbers]


def desk(*numbers, **fields):
    return [queued(number, receiver="desk", **fields) for number in numbers]


HOOKS = ("shop", "hooks")
"""The receiver's balance that paces its endpoint `billing`, where `refund` from `billing` arrives."""


def own_label(*numbers, **fields):
    """`print-label` jobs `shop` sent itself, to its endpoint `jobs`, which has no pace."""
    return [queued(number, sender="shop", name="print-label", **fields) for number in numbers]


def label_attempt(number, attempt=1):
    sent = f'{{"id":"{an_id(number)}","kind":"job","sender":"shop","name":"print-label","payload":{PAYLOAD},"attempt":{attempt}}}'
    return Attempt(an_id(number), "shop", attempt, JOBS_URL, "token-for-shop", sent, NOW_S + LEASE, JOB, "shop", "print-label")


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(queued=shop(1)), ClaimDeliveries(20), Claimed((attempt(1),)), id="a due delivery is claimed"),
        pytest.param(
            dict(queued=shop(1, 2, 3, 4, 5, 6)),
            ClaimDeliveries(20),
            Claimed(tuple(attempt(n) for n in (1, 2, 3, 4))),
            id="at most 4 in flight to one receiver",
        ),
        pytest.param(
            dict(queued=[*shop(1, 2, 3, status=DELIVERING, attempts=1, lease=LIVE), *shop(4, 5)]),
            ClaimDeliveries(20),
            Claimed((attempt(4),)),
            id="with 3 already in flight, 1 more",
        ),
        pytest.param(
            dict(queued=[*shop(1, 2, 3, 4), *crm(5, 6, 7, 8)]),
            ClaimDeliveries(2),
            Claimed((attempt(1), attempt(2))),
            id="room is not exceeded",
        ),
        pytest.param(
            dict(queued=[*shop(1, 2), *crm(3, 4)]),
            ClaimDeliveries(6),
            Claimed((attempt(1), attempt(2), attempt(3, receiver="crm"), attempt(4, receiver="crm"))),
            id="each receiver due is visited, oldest first",
        ),
        pytest.param(dict(queued=shop(1)), ClaimDeliveries(0), Claimed(()), id="no room, nothing claimed"),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], tokens=FakeCallbackTokens(none_for=("shop",))),
            ClaimDeliveries(20),
            Claimed((attempt(2, receiver="crm"),)),
            id="a receiver with no token is skipped",
        ),
        pytest.param(
            dict(queued=shop(1), claimed={"shop"}),
            ClaimDeliveries(20),
            Claimed(()),
            id="a receiver another dispatcher is claiming for is skipped",
        ),
        pytest.param(dict(queued=shop(1), peers=SHOP_DISABLED), ClaimDeliveries(20), Claimed(()), id="a disabled receiver is skipped"),
        pytest.param(
            dict(queued=shop(1), peers=SHOP_DISABLED, disabled=()),
            ClaimDeliveries(20),
            Claimed(()),
            id="a receiver disabled after it was listed is skipped",
        ),
        pytest.param(
            dict(queued=shop(1, attempts=1, due_at=NOW_S + 5)), ClaimDeliveries(20), Claimed(()), id="a retry not yet due is left"
        ),
        pytest.param(
            dict(queued=shop(1, attempts=1, due_at=NOW_S)), ClaimDeliveries(20), Claimed((attempt(1, 2),)), id="a retry due now is claimed"
        ),
        pytest.param(
            dict(queued=shop(1, expires_at=NOW_S)), ClaimDeliveries(20), Claimed(()), id="a pending delivery past its expiry is not claimed"
        ),
        pytest.param(
            dict(queued=shop(1), peers=BILLING_DISABLED), ClaimDeliveries(20), Claimed(()), id="a job whose sender is disabled is cancelled"
        ),
        pytest.param(
            dict(queued=shop(1), peers=(PEERS[0], PEERS[2])), ClaimDeliveries(20), Claimed(()), id="a job whose sender is gone is cancelled"
        ),
        pytest.param(
            dict(queued=shop(1), peers=SHOP_TAKES_NO_REFUND_FROM_BILLING),
            ClaimDeliveries(20),
            Claimed(()),
            id="a job the receiver no longer accepts from the sender is cancelled",
        ),
        pytest.param(
            dict(queued=shop(1), peers=SHOP_ENDPOINT_GONE), ClaimDeliveries(20), Claimed(()), id="a job whose endpoint is gone is cancelled"
        ),
        pytest.param(
            dict(queued=[*shop(1, status=DELIVERING, attempts=1, lease=NOW_S), *shop(2)]),
            ClaimDeliveries(20),
            Claimed((attempt(1, 2), attempt(2))),
            id="an expired lease is put back and counted as an attempt",
        ),
        pytest.param(
            dict(queued=shop(1, status=DELIVERING, attempts=2, lease=NOW_S - 1)),
            ClaimDeliveries(20),
            Claimed((attempt(1, 3),)),
            id="a receiver with only an expired lease is still visited",
        ),
        pytest.param(
            dict(queued=shop(1, status=DELIVERING, attempts=6, lease=NOW_S)),
            ClaimDeliveries(20),
            Claimed(()),
            id="an expired lease on the sixth attempt fails",
        ),
        pytest.param(
            dict(
                peers=WITH_DESK,
                queued=[
                    *shop(1, 2, 3, 4, status=DELIVERING, attempts=1, lease=LIVE),
                    *shop(5, 6),
                    *crm(7, 8, 9, 10, status=DELIVERING, attempts=1, lease=LIVE),
                    *crm(11, 12),
                    *desk(13),
                ],
            ),
            ClaimDeliveries(2),
            Claimed((attempt(13, receiver="desk"),)),
            id="receivers at the cap with older backlogs do not hide one below it",
        ),
        pytest.param(
            dict(peers=WITH_DESK, queued=[*shop(1), *crm(2), *desk(3)], tokens=FakeCallbackTokens(none_for=("shop", "crm"))),
            ClaimDeliveries(2),
            Claimed((attempt(3, receiver="desk"),)),
            id="older receivers with no token do not hide one that has a token",
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], failing={"claim:crm"}),
            ClaimDeliveries(20),
            Claimed((attempt(1),)),
            id="what was claimed before the database failed is handed out",
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], failing={"claim:shop"}),
            ClaimDeliveries(20),
            Claimed((attempt(2, receiver="crm"),)),
            id="a receiver whose claim fails is passed over, and the next is claimed",
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], failing={"claim:shop", "claim:crm"}),
            ClaimDeliveries(20),
            Unreachable(),
            id="every receiver's claim fails",
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], broken={"shop"}),
            ClaimDeliveries(20),
            Claimed((attempt(2, receiver="crm"),)),
            id="a receiver whose claim raises anything else is passed over, and the next is claimed",
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], tokens=FakeCallbackTokens(down=True)),
            ClaimDeliveries(20),
            Claimed(()),
            id="Keycloak does not answer: the round ends, and that is not the database",
        ),
        pytest.param(
            dict(queued=[*shop(1, 2, 3, status=DELIVERING, attempts=1, lease=LIVE), *shop(4), *crm(5)]),
            ClaimDeliveries(1),
            Claimed((attempt(5, receiver="crm"),)),
            id="a receiver with fewer attempts in flight comes before one with an older backlog",
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], failing={"commit:crm"}),
            ClaimDeliveries(20),
            Claimed((attempt(1),)),
            id="a claim whose commit fails hands out none of its attempts",
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], failing={"commit:shop"}),
            ClaimDeliveries(20),
            Claimed((attempt(2, receiver="crm"),)),
            id="a claim whose commit fails is passed over, and the next is claimed",
        ),
        pytest.param(
            dict(queued=shop(1), failing={"commit:shop"}), ClaimDeliveries(20), Unreachable(), id="the only claim fails to commit"
        ),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], unreadable={"crm"}),
            ClaimDeliveries(20),
            Claimed((attempt(1),)),
            id="what was claimed before a receiver could not be read is handed out",
        ),
        pytest.param(dict(queued=shop(1), unreadable={"shop"}), ClaimDeliveries(20), Unreachable(), id="the only receiver cannot be read"),
        pytest.param(
            dict(queued=[*shop(1), *crm(2)], unreadable={"shop"}),
            ClaimDeliveries(20),
            Claimed((attempt(2, receiver="crm"),)),
            id="a receiver that cannot be read is passed over, and the next is claimed",
        ),
        pytest.param(dict(queued=shop(1), down=True), ClaimDeliveries(20), Unreachable(), id="the database is down"),
        pytest.param(
            dict(queued=shop(1, kind=EVENT), peers=BILLING_PUBLISHES, subscribed=[HEARD]),
            ClaimDeliveries(20),
            Claimed((copy_attempt(1),)),
            id="an event copy goes to the subscription's endpoint, with kind event, the publisher as sender",
        ),
        pytest.param(
            dict(queued=shop(1, kind=EVENT), peers=BILLING_PUBLISHES),
            ClaimDeliveries(20),
            Claimed(()),
            id="a copy whose subscription was removed is cancelled",
        ),
        pytest.param(
            dict(queued=shop(1, kind=EVENT), peers=BILLING_STOPS_LISTING, subscribed=[HEARD]),
            ClaimDeliveries(20),
            Claimed(()),
            id="a copy whose subscriber was taken off the publisher's list is cancelled",
        ),
        pytest.param(
            dict(queued=shop(1, 2), credits={HOOKS: balance(5)}),
            ClaimDeliveries(20),
            Claimed((attempt(1), attempt(2))),
            id="a paced endpoint with credit delivers and takes one for each attempt",
        ),
        pytest.param(
            dict(queued=shop(1), credits={HOOKS: balance(0, refill=EVERY_30_S)}),
            ClaimDeliveries(20),
            Claimed(()),
            id="a paced endpoint that is short waits, and that is not an attempt",
        ),
        pytest.param(
            dict(queued=shop(1, 2), credits={HOOKS: balance(1)}),
            ClaimDeliveries(20),
            Claimed((attempt(1),)),
            id="a paced endpoint with one credit delivers one, and the next waits",
        ),
        pytest.param(
            dict(queued=shop(1), credits={("billing", "hooks"): balance(5), ("shop", "other"): balance(5)}),
            ClaimDeliveries(20),
            Claimed((attempt(1),)),
            id="a pace that names no balance does not pace",
        ),
        pytest.param(
            dict(queued=shop(1, attempts=1, due_at=NOW_S), credits={HOOKS: balance(1)}),
            ClaimDeliveries(20),
            Claimed((attempt(1, 2),)),
            id="a retry takes one again",
        ),
        pytest.param(
            dict(queued=[*shop(1), *own_label(2)], credits={HOOKS: balance(0)}),
            ClaimDeliveries(20),
            Claimed((label_attempt(2),)),
            id="a delivery short of its pace does not hold back one to an endpoint without a pace",
        ),
        pytest.param(
            dict(queued=shop(1), credits={HOOKS: balance(1)}, tokens=FakeCallbackTokens(none_for=("shop",))),
            ClaimDeliveries(20),
            Claimed(()),
            id="with no token nothing is paced",
        ),
        pytest.param(
            dict(queued=shop(1), credits={HOOKS: balance(1)}, failing={"commit:shop"}),
            ClaimDeliveries(20),
            Unreachable(),
            id="a paced claim whose commit fails hands out nothing",
        ),
    ],
)
def test_claim_deliveries(given, when, then):
    assert controller(**given).claim(when) == then


def test_the_body_holds_the_delivery_and_the_payload_as_sent():
    payload = '{"text": "ação ✓", "n": 1.0e10}'
    claimed = controller(queued=shop(1, payload=payload)).claim(ClaimDeliveries(20))
    sent = claimed.attempts[0].body
    assert json.loads(sent) == {
        "id": an_id(1),
        "kind": "job",
        "sender": "billing",
        "name": "refund",
        "payload": json.loads(payload),
        "attempt": 1,
    }
    assert f'"payload":{payload},' in sent


def test_a_claimed_delivery_is_in_flight_on_a_lease_of_60_seconds():
    queue = FakeQueue(queued=shop(1))
    controller(queue=queue).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts, queue.leases[an_id(1)]) == (DELIVERING, 1, NOW_S + LEASE)


def test_a_receiver_with_no_token_counts_no_attempt_but_its_lapsed_lease_is_put_back():
    queue = FakeQueue(queued=[*shop(1), *shop(2, status=DELIVERING, attempts=1, lease=NOW_S)])
    controller(queue=queue, tokens=FakeCallbackTokens(none_for=("shop",))).claim(ClaimDeliveries(20))
    assert [(row.status, row.attempts) for row in queue.rows.values()] == [(PENDING, 0), (PENDING, 1)]


@pytest.mark.parametrize(
    "peers, after",
    [
        pytest.param(SHOP_DISABLED, (PENDING, 1), id="of a disabled receiver, to wait"),
        pytest.param(PEERS[1:], (CANCELLED, 1), id="of a receiver that is gone, and then cancelled"),
    ],
)
def test_a_lapsed_lease_is_put_back(peers, after):
    disabled = {peer.name for peer in peers if peer.disabled}
    queue = FakeQueue(queued=shop(1, status=DELIVERING, attempts=1, lease=NOW_S), disabled=disabled)
    controller(peers=peers, queue=queue).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == after


@pytest.mark.parametrize(
    "peers",
    [
        pytest.param(SHOP_DISABLED, id="a disabled receiver"),
        pytest.param(PEERS[1:], id="a receiver that is gone"),
    ],
)
def test_no_token_is_asked_for(peers):
    tokens = FakeCallbackTokens()
    queue = FakeQueue(queued=shop(1, status=DELIVERING, attempts=1, lease=NOW_S), disabled={peer.name for peer in peers if peer.disabled})
    controller(peers=peers, queue=queue, tokens=tokens).claim(ClaimDeliveries(20))
    assert tokens.asked == []


def test_the_token_is_fetched_before_the_claim_begins():
    queue, tokens = FakeQueue(queued=shop(1), claimed={"shop"}), FakeCallbackTokens()
    controller(queue=queue, tokens=tokens).claim(ClaimDeliveries(20))
    assert tokens.asked == ["shop"]


def test_without_a_token_a_job_that_lost_its_consent_is_still_cancelled_and_recorded():
    queue, outcomes = FakeQueue(queued=shop(1)), Mock(spec=Outcomes)
    controller(peers=BILLING_DISABLED, queue=queue, outcomes=outcomes, tokens=FakeCallbackTokens(none_for=("shop",))).claim(
        ClaimDeliveries(20)
    )
    outcomes.records.assert_called_once_with((queue.rows[an_id(1)],))
    assert queue.rows[an_id(1)].status == CANCELLED


def test_a_claim_whose_commit_fails_hands_out_and_records_nothing_of_it():
    queue, outcomes = (
        FakeQueue(queued=[*shop(1), *crm(2, status=DELIVERING, attempts=6, lease=NOW_S), *crm(3)], failing={"commit:crm"}),
        Mock(spec=Outcomes),
    )
    claimed = controller(queue=queue, outcomes=outcomes).claim(ClaimDeliveries(20))
    assert claimed == Claimed((attempt(1),))
    outcomes.records.assert_not_called()


def test_time_is_read_again_for_each_receiver_and_for_the_lease():
    clock = FakeClock(NOW)
    queue = FakeQueue(queued=[*shop(1), *crm(2, expires_at=NOW_S + 5)])
    claimed = controller(queue=queue, clock=clock, tokens=FakeCallbackTokens(clock=clock, slow=10)).claim(ClaimDeliveries(20))
    expected = Claimed((attempt(1, claimed_at=NOW_S + 10),))
    assert (claimed, queue.leases[an_id(1)], queue.rows[an_id(2)].attempts) == (expected, NOW_S + 10 + LEASE, 0)


def test_a_delivery_that_expires_while_the_token_is_fetched_is_not_taken():
    clock = FakeClock(NOW)
    queue = FakeQueue(queued=shop(1, expires_at=NOW_S + 5))
    claimed = controller(queue=queue, clock=clock, tokens=FakeCallbackTokens(clock=clock, slow=10)).claim(ClaimDeliveries(20))
    assert (claimed, queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == (Claimed(()), PENDING, 0)


@pytest.mark.parametrize(
    "peers",
    [
        pytest.param(BILLING_DISABLED, id="the sender is disabled"),
        pytest.param((PEERS[0], PEERS[2]), id="the sender is gone"),
        pytest.param(SHOP_TAKES_NO_REFUND_FROM_BILLING, id="the receiver no longer accepts it from the sender"),
        pytest.param(SHOP_ENDPOINT_GONE, id="the endpoint is gone"),
    ],
)
def test_a_job_that_lost_its_consent_is_cancelled_and_recorded_not_delivered(peers):
    queue, outcomes = FakeQueue(queued=shop(1)), Mock(spec=Outcomes)
    controller(peers=peers, queue=queue, outcomes=outcomes).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == (CANCELLED, 0)
    outcomes.records.assert_called_once_with((queue.rows[an_id(1)],))


def test_a_lost_sixth_attempt_fails_and_is_recorded():
    queue, outcomes = FakeQueue(queued=shop(1, status=DELIVERING, attempts=6, lease=NOW_S)), Mock(spec=Outcomes)
    controller(queue=queue, outcomes=outcomes).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == (FAILED, 6)
    outcomes.records.assert_called_once_with((queue.rows[an_id(1)],))


def test_an_attempt_never_shows_its_url_token_or_payload():
    secret = Attempt(
        an_id(1),
        "shop",
        1,
        "https://shop.example/hook?key=s3cret",
        "tok3n",
        body(1, payload='{"card": "4242"}'),
        NOW_S,
        JOB,
        "billing",
        "refund",
    )
    shown = repr(Claimed((secret,))) + repr(DeliverAttempt(secret))
    assert not any(text in shown for text in ("s3cret", "tok3n", "4242"))


@pytest.mark.parametrize(
    "peers, subscribed",
    [
        pytest.param(BILLING_PUBLISHES, [], id="its subscription was removed"),
        pytest.param(BILLING_STOPS_LISTING, [HEARD], id="its subscriber was taken off the publisher's list"),
        pytest.param(BILLING_PUBLISHES, [Subscription("billing", "refund", "shop", "gone")], id="its endpoint is gone"),
        pytest.param(PEERS, [HEARD], id="the publisher no longer declares the event"),
    ],
)
def test_an_event_copy_that_lost_its_consent_is_cancelled_and_recorded(peers, subscribed):
    queue, outcomes = FakeQueue(queued=shop(1, kind=EVENT)), Mock(spec=Outcomes)
    controller(peers=peers, queue=queue, outcomes=outcomes, subscribed=subscribed).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == (CANCELLED, 0)
    outcomes.records.assert_called_once_with((queue.rows[an_id(1)],))


def test_each_paced_attempt_takes_one_from_the_receiver_s_balance_only():
    queue = FakeQueue(queued=shop(1, 2), credits={HOOKS: balance(5), ("billing", "hooks"): balance(5)})
    controller(queue=queue).claim(ClaimDeliveries(20))
    assert (queue.credits[HOOKS][0], queue.credits["billing", "hooks"][0]) == (3, 5)


@pytest.mark.parametrize(
    "refill, due_at",
    [
        pytest.param(EVERY_30_S, NOW_S + 30, id="until the balance would hold one"),
        pytest.param(Refill(), NOW_S + 60, id="60 seconds when it never refills by itself"),
    ],
)
def test_a_delivery_short_of_its_pace_waits_with_no_attempt_counted(refill, due_at):
    queue = FakeQueue(queued=shop(1), credits={HOOKS: balance(0, refill=refill)})
    controller(queue=queue).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts, queue.due_at[an_id(1)], queue.leases[an_id(1)]) == (
        PENDING,
        0,
        due_at,
        None,
    )
    assert queue.credits[HOOKS][0] == 0


def test_a_retry_takes_one_again():
    clock = FakeClock(NOW)
    queue = FakeQueue(queued=shop(1), credits={HOOKS: balance(2)})
    relay = controller(queue=queue, clock=clock, callbacks=FakeCallbacks({BILLING_URL: 500}))
    (first,) = relay.claim(ClaimDeliveries(20)).attempts
    relay.deliver(DeliverAttempt(first))
    clock.advance(10)
    (second,) = relay.claim(ClaimDeliveries(20)).attempts
    assert (first.number, second.number, queue.credits[HOOKS][0]) == (1, 2, 0)


def rounds(relay, queue, clock, count, arriving=lambda second: ()):
    """Claims and delivers once a second for `count` seconds; `arriving(second)` queues deliveries before each round.
    The IDs in the order they were delivered."""
    delivered = []
    for second in range(count):
        for entry in arriving(second):
            queue.add(entry)
        for one in relay.claim(ClaimDeliveries(20)).attempts:
            if isinstance(relay.deliver(DeliverAttempt(one)), Delivered):
                delivered.append(one.id)
        clock.advance(1)
    return delivered


def test_a_paced_backlog_does_not_starve_the_receiver_s_deliveries_to_an_endpoint_without_a_pace():
    """Twelve paced deliveries, more than the places, and one credit every 2 seconds; one unpaced delivery arrives at
    each round. Each unpaced one is delivered in the round it arrives or the next."""
    clock = FakeClock(NOW)
    queue = FakeQueue(queued=shop(*range(1, 13)), credits={HOOKS: balance(1, refill=Refill(STEADY, 1, 2))})
    relay = controller(queue=queue, clock=clock, callbacks=FakeCallbacks({BILLING_URL: 204, JOBS_URL: 204}))
    arrived = {}

    def arriving(second):
        arrived[an_id(100 + second)] = second
        return own_label(100 + second)

    delivered = rounds(relay, queue, clock, 10, arriving)
    labels = [id for id in delivered if id in arrived]
    assert labels == list(arrived)
    assert all(queue.delivered_at[id] - NOW_S - arrived[id] <= 1 for id in labels)


def test_a_paced_route_is_served_first_in_first_out():
    """Paced deliveries arrive faster than the pace pays for them: each is delivered in the order it was sent, none
    overtaking an older one that waits."""
    clock = FakeClock(NOW)
    queue = FakeQueue(queued=shop(1, 2, 3), credits={HOOKS: balance(1, refill=Refill(STEADY, 1, 3))})
    relay = controller(queue=queue, clock=clock, callbacks=FakeCallbacks({BILLING_URL: 204}))
    delivered = rounds(relay, queue, clock, 40, lambda second: shop(10 + second) if second < 8 else ())
    assert delivered == [an_id(n) for n in (1, 2, 3, *range(10, 18))]


def test_no_credit_is_taken_for_deliveries_made_to_wait():
    queue = FakeQueue(queued=shop(1, 2, 3, 4), credits={HOOKS: balance(2)})
    claimed = controller(queue=queue).claim(ClaimDeliveries(20))
    assert (len(claimed.attempts), queue.credits[HOOKS][0], queue.paced) == (2, 0, [("hooks", "hooks")])
    assert [(queue.rows[an_id(n)].status, queue.rows[an_id(n)].attempts) for n in (3, 4)] == [(PENDING, 0)] * 2


def test_a_short_pace_makes_every_due_delivery_of_each_short_route_wait():
    """`refund` from `billing` and from `shop` are two routes, both short, made to wait together; the row due later
    keeps its time."""
    queue = FakeQueue(
        queued=[*shop(1, 2, 3, 4, 5, 6), *shop(7, sender="shop"), *shop(8, attempts=1, due_at=NOW_S + 300)],
        credits={HOOKS: balance(0, refill=EVERY_30_S)},
    )
    controller(queue=queue).claim(ClaimDeliveries(20))
    assert [queue.due_at[an_id(n)] for n in range(1, 9)] == [NOW_S + 30] * 7 + [NOW_S + 300]
    assert queue.steps.count("wait_routes") == 1
    assert all(queue.rows[an_id(n)].attempts == 0 for n in range(1, 8))


def test_a_route_is_made_to_wait_before_any_balance_is_locked():
    """The route's rows are locked by the wait, so it comes before `paced`, which locks the balances last."""
    queue = FakeQueue(queued=[*shop(1, 2), *shop(3, sender="shop", name="refund")], credits={HOOKS: balance(1)})
    controller(queue=queue).claim(ClaimDeliveries(20))
    assert (queue.steps, queue.paced) == (["wait_routes", "paced"], [("hooks",)])


def test_a_full_balance_that_refills_makes_the_rest_wait_until_its_next_credit():
    queue = FakeQueue(queued=shop(1, 2), credits={HOOKS: balance(1, capacity=1, refill=Refill(STEADY, 1, 2))})
    controller(queue=queue).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(1)].status, queue.due_at[an_id(2)]) == (DELIVERING, NOW_S + 2)


def routed(count, pace="hooks"):
    """`shop` as it takes `refund` from `billing`, and the jobs `r0`..`r<count - 1>` from `billing` at the endpoint
    `billing`, paced by `hooks`; with `pace="calls"`, at an endpoint `desk` paced by `calls` instead."""
    endpoints = {**SHOP_ENDPOINTS, "desk": ("https://shop.example/desk", "calls")}
    where = "billing" if pace == "hooks" else "desk"
    accepts = {**SHOP_ACCEPTS, **{f"r{n}": (where, ("billing",)) for n in range(count)}}
    return a_peer(endpoints=endpoints, accepts=accepts)


def spread(count, start=1, route_start=0):
    """One job for each of `count` routes `r<route_start>`.. from `billing` to `shop`, numbered from `start`."""
    return [queued(start + n, name=f"r{route_start + n}") for n in range(count)]


@pytest.mark.parametrize("routes", [12, 20, 40])
def test_a_paced_backlog_over_many_routes_does_not_starve_the_receiver_s_deliveries_without_a_pace(routes):
    """Two jobs on each of many paced routes, more than the places many times over, one credit every 2 seconds, and
    one unpaced delivery arriving at each round: each unpaced one is delivered in the round it arrives or the next."""
    clock = FakeClock(NOW)
    backlog = [*spread(routes), *spread(routes, start=1000)]
    queue = FakeQueue(queued=backlog, credits={HOOKS: balance(1, capacity=1, refill=Refill(STEADY, 1, 2))})
    callbacks = FakeCallbacks({BILLING_URL: 204, JOBS_URL: 204})
    relay = controller(peers=(routed(routes), *PEERS[1:]), queue=queue, clock=clock, callbacks=callbacks)
    arrived = {}

    def arriving(second):
        arrived[an_id(5000 + second)] = second
        return own_label(5000 + second)

    delivered = rounds(relay, queue, clock, 60, arriving)
    labels = [id for id in delivered if id in arrived]
    assert labels == list(arrived)
    assert max(queue.delivered_at[id] - NOW_S - arrived[id] for id in labels) <= 1
    paced = [id for id in delivered if id not in arrived]
    assert min(25, 2 * routes) <= len(paced) <= 31


def test_each_paced_route_is_served_first_in_first_out_however_many_there_are():
    clock = FakeClock(NOW)
    backlog = [*spread(12), *spread(12, start=100), *spread(12, start=200)]
    queue = FakeQueue(queued=backlog, credits={HOOKS: balance(1, capacity=1, refill=Refill(STEADY, 1, 1))})
    relay = controller(peers=(routed(12), *PEERS[1:]), queue=queue, clock=clock, callbacks=FakeCallbacks({BILLING_URL: 204}))
    delivered = rounds(relay, queue, clock, 60)
    assert len(delivered) == 36
    for route in range(12):
        mine = [id for id in delivered if queue.rows[id].name == f"r{route}"]
        assert mine == [an_id(1 + route), an_id(100 + route), an_id(200 + route)]


def test_the_claim_keeps_looking_past_short_routes_and_shares_the_credits_once():
    """Ten paced routes, two credits: the first two routes go, every other one waits, and the two unpaced jobs behind
    them all fill the places left; the credits are taken in one call, the balance locked once."""
    queue = FakeQueue(queued=[*spread(10), *own_label(11, 12)], credits={HOOKS: balance(2)})
    claimed = controller(peers=(routed(10), *PEERS[1:]), queue=queue).claim(ClaimDeliveries(20))
    assert {one.id for one in claimed.attempts} == {an_id(1), an_id(2), an_id(11), an_id(12)}
    assert (queue.paced, queue.credits[HOOKS][0]) == ([("hooks", "hooks")], 0)
    assert [queue.due_at[an_id(n)] for n in range(3, 11)] == [NOW_S + 60] * 8
    assert queue.steps[-1] == "paced"


def test_several_paces_on_one_receiver_are_each_shared_out_on_their_own():
    """`hooks` holds one credit and `calls` two: one job of the `hooks` routes and two of the `calls` routes go."""
    shop_peer = a_peer(
        endpoints={**SHOP_ENDPOINTS, "desk": ("https://shop.example/desk", "calls")},
        accepts={**SHOP_ACCEPTS, **{f"r{n}": ("billing" if n < 6 else "desk", ("billing",)) for n in range(12)}},
    )
    queue = FakeQueue(queued=spread(12), credits={HOOKS: balance(1), ("shop", "calls"): balance(2)})
    claimed = controller(peers=(shop_peer, *PEERS[1:]), queue=queue).claim(ClaimDeliveries(20))
    assert {one.id for one in claimed.attempts} == {an_id(1), an_id(7), an_id(8)}
    assert (queue.credits[HOOKS][0], queue.credits["shop", "calls"][0]) == (0, 0)
    assert queue.paced == [("hooks", "calls", "calls")]


def test_the_claim_ends_when_every_due_delivery_is_paced_and_short():
    queue = FakeQueue(queued=spread(40), credits={HOOKS: balance(0)})
    claimed = controller(peers=(routed(40), *PEERS[1:]), queue=queue).claim(ClaimDeliveries(20))
    assert (claimed.attempts, queue.paced) == ((), [])
    assert {queue.due_at[an_id(n)] for n in range(1, 41)} == {NOW_S + 60}
    assert all(queue.rows[an_id(n)].attempts == 0 for n in range(1, 41))


def test_a_round_visits_no_further_receiver_once_5_seconds_have_passed():
    """Each token takes Keycloak 3 seconds: `shop` is visited at once and `crm` after 3 seconds; by `desk`'s turn 6
    seconds have passed, so the round ends and hands out what it claimed."""
    clock = FakeClock(NOW)
    queue, tokens = FakeQueue(queued=[*shop(1), *crm(2), *desk(3)]), FakeCallbackTokens(clock=clock, slow=3)
    claimed = controller(peers=WITH_DESK, queue=queue, clock=clock, tokens=tokens).claim(ClaimDeliveries(20))
    assert claimed == Claimed((attempt(1, claimed_at=NOW_S + 3), attempt(2, receiver="crm", claimed_at=NOW_S + 6)))
    assert (tokens.asked, queue.rows[an_id(3)].status) == (["shop", "crm"], PENDING)


def test_a_receiver_keycloak_gives_no_token_waits_a_minute_and_leaves_the_due_list():
    queue = FakeQueue(queued=shop(1, 2))
    controller(queue=queue, tokens=FakeCallbackTokens(none_for=("shop",))).claim(ClaimDeliveries(20))
    assert [(queue.rows[an_id(n)].status, queue.rows[an_id(n)].attempts, queue.due_at[an_id(n)]) for n in (1, 2)] == [
        (PENDING, 0, NOW_S + 60)
    ] * 2
    assert queue.due(NOW_S + 59, 100) == ()
    assert queue.due(NOW_S + 60, 100) == ("shop",)


def test_while_keycloak_does_not_answer_the_first_receiver_s_lapsed_lease_is_put_back_and_its_deliveries_wait_their_turn():
    queue = FakeQueue(queued=[*shop(1), *shop(2, status=DELIVERING, attempts=1, lease=NOW_S), *crm(3)])
    tokens = FakeCallbackTokens(down=True)
    claimed = controller(queue=queue, tokens=tokens).claim(ClaimDeliveries(20))
    assert (claimed, tokens.asked) == (Claimed(()), ["shop"])
    assert [(queue.rows[an_id(n)].status, queue.due_at[an_id(n)]) for n in (1, 2, 3)] == [
        (PENDING, None),
        (PENDING, NOW_S),
        (PENDING, None),
    ]


def test_when_every_receiver_s_claim_raises_the_error_is_raised():
    with pytest.raises(RuntimeError):
        controller(queued=[*shop(1), *crm(2)], broken={"shop", "crm"}).claim(ClaimDeliveries(20))


def test_a_receiver_passed_over_for_an_error_keeps_its_deliveries_as_they_were():
    queue = FakeQueue(queued=[*shop(1), *crm(2)], failing={"commit:shop"})
    controller(queue=queue).claim(ClaimDeliveries(20))
    assert (queue.rows[an_id(2)].status, queue.rows[an_id(2)].attempts) == (DELIVERING, 1)


def test_a_short_pace_makes_every_due_delivery_it_paces_wait_in_one_statement():
    """Forty routes share the pace `hooks`, which holds nothing: one statement makes them all wait, not one a route."""
    queue = FakeQueue(queued=spread(40), credits={HOOKS: balance(0)})
    controller(peers=(routed(40), *PEERS[1:]), queue=queue).claim(ClaimDeliveries(20))
    assert queue.steps == ["wait_routes"]
    assert {queue.due_at[an_id(n)] for n in range(1, 41)} == {NOW_S + 60}


def test_a_short_pace_makes_the_event_copies_it_paces_wait_too():
    """`shop` hears `billing.refund` at its endpoint `billing`, paced by `hooks` as the job `refund` is: a short job
    makes the copies wait with it, and the copy of an event heard elsewhere goes."""
    subscribed = [HEARD_PACED, Subscription("crm", "notice", "shop", "jobs")]
    peers = (PEERS[0], a_peer("billing", accepts={}, publishes={"refund": ("shop",)}), a_peer("crm", publishes={"notice": ("shop",)}))
    copies = [queued(2, kind=EVENT), queued(3, kind=EVENT, sender="crm", name="notice")]
    queue = FakeQueue(queued=[*shop(1), *copies], credits={HOOKS: balance(0)})
    claimed = controller(peers=peers, queue=queue, subscribed=subscribed).claim(ClaimDeliveries(20))
    assert [one.id for one in claimed.attempts] == [an_id(3)]
    assert (queue.due_at[an_id(1)], queue.due_at[an_id(2)], queue.steps) == (NOW_S + 60, NOW_S + 60, ["wait_routes"])


def test_a_pace_that_names_no_balance_is_read_once():
    """`calls` names no balance of `shop`'s; the short `hooks` makes the claim read on, and `calls` is not read again."""
    queue = FakeQueue(queued=[*spread(1), *shop(2, 3, 4), *spread(1, start=5, route_start=1)], credits={HOOKS: balance(0)})
    claimed = controller(peers=(routed(2, pace="calls"), *PEERS[1:]), queue=queue).claim(ClaimDeliveries(20))
    assert ([one.id for one in claimed.attempts], queue.read) == ([an_id(1), an_id(5)], [("calls", "hooks")])


def test_a_receiver_passed_over_is_logged_with_its_error_s_kind_only(caplog):
    controller(queued=[*shop(1), *crm(2)], broken={"shop"}).claim(ClaimDeliveries(20))
    assert "The claim for shop raised RuntimeError" in caplog.text
    assert "cannot be read" not in caplog.text


def test_what_one_receiver_s_claim_made_final_is_recorded_in_one_call():
    queue, outcomes = FakeQueue(queued=[*shop(1, 2), *shop(3, status=DELIVERING, attempts=6, lease=NOW_S)]), Mock(spec=Outcomes)
    controller(peers=BILLING_DISABLED, queue=queue, outcomes=outcomes).claim(ClaimDeliveries(20))
    outcomes.records.assert_called_once_with(tuple(queue.rows[an_id(n)] for n in (3, 1, 2)))
    outcomes.record.assert_not_called()
