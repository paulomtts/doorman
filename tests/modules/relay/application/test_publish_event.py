"""Use case: an app publishes an event, and each app subscribed that it lets hear it gets a copy."""

from unittest.mock import Mock

import pytest

from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.ports.queue import Lines, Publication
from app.modules.relay.contract import (
    Published,
    PublishEvent,
    Refused,
    Rejected,
    Short,
    Subscribe,
    TooLarge,
    Unreachable,
)
from app.modules.relay.domain.delivery import EVENT, PENDING, Skip, Subscription
from tests.fakes.relay import FakeQueue, FakeSubscriptions
from tests.modules.relay.application.helpers import EVERY_30_S, balance, controller
from tests.modules.relay.builders import AN_ID, NOW_S, a_peer, records

PAYLOAD = '{"order": 42}'
SHOP = a_peer(publishes={"order-shipped": ("crm", "billing")})
CRM, BILLING, DESK = (a_peer(name, accepts={}) for name in ("crm", "billing", "desk"))
PEERS = (SHOP, CRM, BILLING, DESK)
"""`shop` publishes `order-shipped` and lets `crm` and `billing` hear it; `desk` is not listed."""
TO_CRM = Subscription("shop", "order-shipped", "crm", "jobs")
TO_BILLING = Subscription("shop", "order-shipped", "billing", "billing")
BOTH = [TO_CRM, TO_BILLING]
FIRST = Publication("first", 1, ("billing",), {})
NOT_PUBLISHED = "The app's definition does not publish this event."
EVENT_NAME_RULE = "An event's name is a lowercase letter, then up to 39 lowercase letters, digits or hyphens."
BALANCE_RULE = "A balance's name is 1 to 200 characters, with no control or surrogate characters."
DAY = 24 * 60 * 60
EVENTS = ("shop", "events")


def shipped(**fields):
    return PublishEvent("shop", "order-shipped", fields.pop("payload", PAYLOAD), **fields)


def peers(**changed):
    """`PEERS`, with each app named in `changed` replaced by the one given (None: gone)."""
    return tuple(changed.get(peer.name, peer) for peer in PEERS if changed.get(peer.name, peer) is not None)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(subscribed=BOTH), shipped(), Published(AN_ID, 2, 0, {}), id="one copy for each subscriber"),
        pytest.param(dict(), shipped(), Published(AN_ID, 0, 0, {}), id="no subscriber"),
        pytest.param(
            dict(subscribed=BOTH),
            PublishEvent("shop", "order-lost", PAYLOAD),
            Rejected(NOT_PUBLISHED),
            id="an event the definition does not list",
        ),
        pytest.param(dict(), PublishEvent("shop", "Order", PAYLOAD), Rejected(EVENT_NAME_RULE), id="an event's name off the pattern"),
        pytest.param(
            dict(subscribed=BOTH, peers=peers(shop=a_peer(publishes={"order-shipped": ("billing",)}))),
            shipped(),
            Published(AN_ID, 1, 0, {}),
            id="a subscriber the publisher no longer lists gets no copy",
        ),
        pytest.param(
            dict(subscribed=BOTH, peers=peers(crm=a_peer("crm", accepts={}, endpoints={}))),
            shipped(),
            Published(AN_ID, 1, 0, {}),
            id="a subscriber whose endpoint is gone gets no copy",
        ),
        pytest.param(dict(subscribed=BOTH, peers=peers(crm=None)), shipped(), Published(AN_ID, 1, 0, {}), id="a subscriber that is gone"),
        pytest.param(
            dict(subscribed=BOTH, peers=peers(crm=a_peer("crm", disabled=True, accepts={}))),
            shipped(),
            Published(AN_ID, 2, 0, {}),
            id="a disabled subscriber's copy is made and waits",
        ),
        pytest.param(
            dict(subscribed=BOTH, publications={("shop", "k"): (FIRST, NOW_S - 60)}),
            shipped(key="k"),
            Published("first", 1, 1, {}),
            id="the same key again is the first answer",
        ),
        pytest.param(
            dict(subscribed=BOTH, peers=peers(shop=a_peer(disabled=True)), publications={("shop", "k"): (FIRST, NOW_S - 60)}),
            shipped(key="k"),
            Published("first", 1, 1, {}),
            id="the key is looked up before anything else is read",
        ),
        pytest.param(
            dict(subscribed=BOTH, publications={("shop", "k"): (FIRST, NOW_S - DAY)}),
            shipped(key="k"),
            Published(AN_ID, 2, 0, {}),
            id="a key a day old is new",
        ),
        pytest.param(dict(subscribed=BOTH), shipped(payload=f'"{"a" * 65_535}"'), TooLarge(), id="payload too large"),
        pytest.param(dict(), shipped(max_wait=0), Rejected("max_wait is a whole number of seconds from 1 to 604800."), id="max_wait of 0"),
        pytest.param(dict(), shipped(spend={"": 1}), Rejected(BALANCE_RULE), id="a bad spend"),
        pytest.param(
            dict(subscribed=BOTH, credits={EVENTS: balance(0, refill=EVERY_30_S)}),
            shipped(spend={"events": 1}),
            Short(30),
            id="the balance is short",
        ),
        pytest.param(
            dict(subscribed=BOTH, credits={EVENTS: balance(5)}),
            shipped(spend={"events": 2}),
            Published(AN_ID, 2, 0, {"events": 2}),
            id="a publish is charged once, whatever the copies",
        ),
        pytest.param(
            dict(credits={EVENTS: balance(5)}), shipped(spend={"events": 1}), Published(AN_ID, 0, 0, {}), id="no subscriber charges nothing"
        ),
        pytest.param(
            dict(subscribed=BOTH, credits={EVENTS: balance(5)}, records=records(1000, sender="shop", receiver="crm")),
            shipped(spend={"events": 1}),
            Published(AN_ID, 1, 1, {"events": 1}),
            id="one subscriber skipped and one copy made is charged once",
        ),
        pytest.param(dict(subscribed=BOTH), shipped(spend={"events": 1}), Published(AN_ID, 2, 0, {}), id="a balance that does not exist"),
        pytest.param(
            dict(subscribed=BOTH, credits={EVENTS: balance(5, capacity=5)}),
            shipped(spend={"events": 6}),
            Short(None),
            id="more than the capacity is short for good",
        ),
        pytest.param(dict(subscribed=BOTH, peers=peers(shop=a_peer(disabled=True))), shipped(), Refused(), id="a disabled publisher"),
        pytest.param(
            dict(subscribed=BOTH, peers=peers(shop=a_peer(cut_off=NOW_S, publishes=SHOP.publishes))),
            shipped(issued_at=NOW_S),
            Refused(),
            id="a publisher cut off",
        ),
        pytest.param(dict(subscribed=BOTH, peers=peers(shop=None)), shipped(), Refused(), id="a publisher that is gone"),
        pytest.param(dict(subscribed=BOTH, down=True), shipped(), Unreachable(), id="unreachable"),
        pytest.param(
            dict(subscriptions=FakeSubscriptions(BOTH, down=True)), shipped(), Unreachable(), id="the subscriptions cannot be read"
        ),
        pytest.param(
            dict(subscribed=BOTH, records=records(1000, sender="shop", receiver="crm")),
            shipped(),
            Published(AN_ID, 1, 1, {}),
            id="one subscriber's queue is full",
        ),
        pytest.param(
            dict(subscribed=[TO_CRM], records=records(1000, sender="shop", receiver="crm")),
            shipped(),
            Published(AN_ID, 0, 1, {}),
            id="full from this publisher alone",
        ),
        pytest.param(
            dict(subscribed=[TO_CRM], records=records(10_000, sender="desk", receiver="crm")),
            shipped(),
            Published(AN_ID, 0, 1, {}),
            id="full in all",
        ),
        pytest.param(
            dict(subscribed=[TO_CRM], records=records(999, sender="shop", receiver="crm")),
            shipped(),
            Published(AN_ID, 1, 0, {}),
            id="999 waiting leaves a place",
        ),
        pytest.param(
            dict(
                subscribed=BOTH, records=[*records(1000, sender="shop", receiver="crm"), *records(10_000, receiver="billing", start=2000)]
            ),
            shipped(),
            Published(AN_ID, 0, 2, {}),
            id="every subscriber's queue is full",
        ),
        pytest.param(
            dict(subscribed=BOTH, records=records(10_000, sender="desk", receiver="crm"), credits={EVENTS: balance(0, refill=EVERY_30_S)}),
            shipped(spend={"events": 1}),
            Short(30),
            id="a short balance refuses a publish that makes a copy",
        ),
        pytest.param(
            dict(subscribed=[TO_CRM], records=records(10_000, sender="desk", receiver="crm"), credits={EVENTS: balance(0)}),
            shipped(spend={"events": 1}),
            Published(AN_ID, 0, 1, {}),
            id="every subscriber skipped charges nothing, and a short balance does not refuse it",
        ),
    ],
)
def test_publish_event(given, when, then):
    assert controller(**({"peers": PEERS} | given)).publish(when) == then


def test_each_copy_is_an_event_from_the_publisher_of_one_publication():
    queue = FakeQueue()
    published = controller(peers=PEERS, queue=queue, subscribed=BOTH).publish(shipped(max_wait=60))
    assert {(row.kind, row.sender, row.receiver, row.name, row.status, row.publication) for row in queue.rows.values()} == {
        (EVENT, "shop", "crm", "order-shipped", PENDING, published.id),
        (EVENT, "shop", "billing", "order-shipped", PENDING, published.id),
    }
    assert {(job.payload, job.expires_at) for job in queue.jobs.values()} == {(PAYLOAD, NOW_S + 60)}
    assert len(queue.rows) == 2


def test_no_subscriber_queues_nothing():
    queue = FakeQueue()
    controller(peers=PEERS, queue=queue).publish(shipped())
    assert queue.rows == {}


def test_a_new_subscriber_gets_nothing_published_before_it_subscribed():
    queue, held = FakeQueue(), FakeSubscriptions([TO_BILLING])
    relay = controller(peers=PEERS, queue=queue, subscriptions=held)
    relay.publish(shipped())
    relay.subscribe(Subscribe("crm", ("shop.order-shipped",), "jobs"))
    assert [row.receiver for row in queue.rows.values()] == ["billing"]
    relay.publish(shipped())
    assert sorted(row.receiver for row in queue.rows.values()) == ["billing", "billing", "crm"]


def test_the_same_key_again_queues_nothing_more():
    queue = FakeQueue()
    relay = controller(peers=PEERS, queue=queue, subscribed=BOTH)
    answers = [relay.publish(shipped(key="k")) for _ in range(2)]
    assert answers[0] == answers[1] == Published(AN_ID, 2, 0, {})
    assert len(queue.rows) == 2


def test_one_subscriber_s_queue_full_skips_only_it_and_keeps_one_line_for_a_dispatcher():
    queue, outcomes = FakeQueue(records(1000, sender="shop", receiver="crm")), Mock(spec=Outcomes)
    published = controller(peers=PEERS, queue=queue, outcomes=outcomes, subscribed=BOTH).publish(shipped())
    assert published == Published(AN_ID, 1, 1, {})
    assert [row.receiver for row in queue.rows.values() if row.sender == "shop"] == ["crm"] * 1000 + ["billing"]
    assert queue.lines(100) == Lines((), (Skip(published.id, "shop", "order-shipped", ("crm",)),))
    assert outcomes.mock_calls == []


def test_every_subscriber_s_queue_full_queues_nothing_and_keeps_one_line_naming_them_all():
    full = [*records(1000, sender="shop", receiver="crm"), *records(10_000, receiver="billing", start=2000)]
    queue, outcomes = FakeQueue(full), Mock(spec=Outcomes)
    published = controller(peers=PEERS, queue=queue, outcomes=outcomes, subscribed=BOTH).publish(shipped())
    assert (published, len(queue.rows), queue.jobs) == (Published(AN_ID, 0, 2, {}), 11_000, {})
    assert queue.lines(100) == Lines((), (Skip(published.id, "shop", "order-shipped", ("billing", "crm")),))
    assert outcomes.mock_calls == []


def test_the_same_key_again_after_a_skip_answers_the_first_and_keeps_no_second_line():
    queue, outcomes = FakeQueue(records(1000, sender="shop", receiver="crm")), Mock(spec=Outcomes)
    relay = controller(peers=PEERS, queue=queue, outcomes=outcomes, subscribed=BOTH)
    first = relay.publish(shipped(key="k"))
    again = relay.publish(shipped(key="k"))
    assert again == first == Published(AN_ID, 1, 1, {})
    assert queue.lines(100) == Lines((), (Skip(first.id, "shop", "order-shipped", ("crm",)),))
    assert outcomes.mock_calls == []


def test_a_key_another_request_published_under_first_keeps_no_line():
    """The queue found the key's first answer itself, inside its transaction: that publish's line was kept by it."""
    queue, outcomes = FakeQueue(publications={("shop", "k"): (FIRST, NOW_S)}), Mock(spec=Outcomes)
    queue.published = lambda publisher, key, now: None
    assert controller(peers=PEERS, queue=queue, outcomes=outcomes, subscribed=BOTH).publish(shipped(key="k")) == Published(
        "first", 1, 1, {}
    )
    assert (queue.lines(100), outcomes.mock_calls) == (Lines((), ()), [])


def test_a_publish_with_no_skip_keeps_no_line():
    queue, outcomes = FakeQueue(), Mock(spec=Outcomes)
    controller(peers=PEERS, queue=queue, outcomes=outcomes, subscribed=BOTH).publish(shipped())
    assert (queue.lines(100), outcomes.mock_calls) == (Lines((), ()), [])


def test_a_subscriber_no_longer_listed_costs_no_read_of_its_app():
    """Only a subscriber the publisher still lets hear the event is read."""
    publisher = a_peer(publishes={"order-shipped": ("billing",)})
    relay = controller(peers=(publisher, BILLING), unreadable={"crm"}, subscribed=BOTH)
    assert relay.publish(shipped()) == Published(AN_ID, 1, 0, {})


def test_a_publish_s_repr_never_shows_its_payload():
    assert "hunter2" not in repr(shipped(payload='{"secret": "hunter2"}'))


def test_a_short_publish_makes_nothing_and_takes_nothing():
    queue = FakeQueue(credits={EVENTS: balance(1)})
    assert controller(peers=PEERS, queue=queue, subscribed=BOTH).publish(shipped(spend={"events": 2})) == Short(None)
    assert (queue.rows, queue.paid, queue.credits) == ({}, {}, {EVENTS: balance(1)})


def test_the_same_key_again_charges_nothing_more():
    queue = FakeQueue(credits={EVENTS: balance(5)})
    relay = controller(peers=PEERS, queue=queue, subscribed=BOTH)
    answers = [relay.publish(shipped(key="k", spend={"events": 1})) for _ in range(2)]
    assert answers[0] == answers[1] == Published(AN_ID, 2, 0, {"events": 1})
    assert (len(queue.rows), queue.credits[EVENTS][0]) == (2, 4)
