"""Use case: an app sends a job to one app or several, itself included."""

import pytest

from app.modules.relay.application.ports.queue import Accepted
from app.modules.relay.contract import (
    DeliveriesRead,
    DeliveryView,
    Full,
    ReadDeliveries,
    Refused,
    Rejected,
    SendJobs,
    Sent,
    Short,
    TooLarge,
    Unknown,
    Unreachable,
)
from app.modules.relay.domain.delivery import DELIVERED, JOB, PENDING
from tests.fakes.relay import FakeQueue
from tests.modules.relay.application.helpers import EVERY_30_S, PEERS, balance, controller
from tests.modules.relay.builders import AN_ID, NOW_S, a_peer, records

PAYLOAD = '{"order": 42}'
NAME_RULE = "A job's name is a lowercase letter, then up to 39 lowercase letters, digits or hyphens."
TARGET_RULE = "An app's name is a lowercase letter, then 1 to 39 lowercase letters, digits or hyphens."
PAYLOAD_RULE = "The payload must be a JSON value whose text is valid UTF-8."
BALANCE_RULE = "A balance's name is 1 to 200 characters, with no control or surrogate characters."
AMOUNT_RULE = "Each amount must be a whole number from 1 to 1000000000000."
KEY_RULE = "A key is 1 to 100 characters, with no control or surrogate characters."
BILLING_DISABLED = (PEERS[0], a_peer("billing", disabled=True, accepts={}), PEERS[2])
BILLING_CUT_OFF = (PEERS[0], a_peer("billing", cut_off=NOW_S, accepts={}), PEERS[2])
SHOP_DISABLED = (a_peer(disabled=True), *PEERS[1:])
SHOP_WITHDRAWN = (a_peer(accepts={"refund": ("billing", ())}), *PEERS[1:])
FIRST = Accepted({"shop": "first"}, {})
LABELS, STAMPS = ("billing", "labels"), ("billing", "stamps")
WITH_DESK = (*PEERS, a_peer("desk", accepts={"refund": ("jobs", ("billing",))}))
DAY = 24 * 60 * 60


def refund(*to, **fields):
    return SendJobs("billing", to or ("shop",), "refund", fields.pop("payload", PAYLOAD), **fields)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(), SendJobs("shop", ("shop",), "print-label", PAYLOAD), Sent({"shop": AN_ID}, {}), id="an app sends itself a job"
        ),
        pytest.param(
            dict(), refund("shop", "crm"), Sent({"shop": AN_ID, "crm": AN_ID}, {}), id="one payload to several apps makes one job each"
        ),
        pytest.param(dict(), refund("shop", "shop"), Sent({"shop": AN_ID}, {}), id="a target named twice gets one job"),
        pytest.param(dict(), refund("nobody"), Unknown(), id="no such app"),
        pytest.param(dict(), SendJobs("billing", ("shop",), "archive", PAYLOAD), Unknown(), id="the app does not take that name"),
        pytest.param(
            dict(), SendJobs("billing", ("shop",), "print-label", PAYLOAD), Unknown(), id="the app does not take it from this sender"
        ),
        pytest.param(dict(), refund("shop", "nobody"), Unknown(), id="one bad target refuses the whole list"),
        pytest.param(dict(peers=SHOP_DISABLED), refund(), Sent({"shop": AN_ID}, {}), id="a disabled receiver's job is accepted and waits"),
        pytest.param(dict(), refund(payload=f'"{"a" * 65_535}"'), TooLarge(), id="a payload over 64 KiB"),
        pytest.param(dict(), refund(payload=f'"{"é" * 30_000}"'), Sent({"shop": AN_ID}, {}), id="non-ASCII text counts its bytes"),
        pytest.param(
            dict(),
            refund(max_wait=0),
            Rejected("max_wait is a whole number of seconds from 1 to 604800."),
            id="max_wait of 0",
        ),
        pytest.param(dict(), refund(*(f"app-{i}" for i in range(101))), Rejected("Send to 1 to 100 apps."), id="101 targets"),
        pytest.param(dict(), SendJobs("billing", (), "refund", PAYLOAD), Rejected("Send to 1 to 100 apps."), id="no target"),
        pytest.param(dict(), SendJobs("billing", "shop", "refund", PAYLOAD), Rejected("Send to 1 to 100 apps."), id="a bare string"),
        pytest.param(dict(), refund("shop\n"), Rejected(TARGET_RULE), id="a control character in a target"),
        pytest.param(dict(), refund("sh\ud800p"), Rejected(TARGET_RULE), id="a lone surrogate in a target"),
        pytest.param(dict(), SendJobs("billing", ("shop",), "ref\ud800", PAYLOAD), Rejected(NAME_RULE), id="a lone surrogate in a name"),
        pytest.param(dict(), refund(payload='"\ud800"'), Rejected(PAYLOAD_RULE), id="a payload that cannot be encoded"),
        pytest.param(dict(), refund(payload='{"a": 1'), Rejected(PAYLOAD_RULE), id="a payload that is not JSON"),
        pytest.param(dict(), refund(key="k\x00"), Rejected(KEY_RULE), id="a control character in a key"),
        pytest.param(
            dict(credits={LABELS: balance(5)}),
            refund(spend={"labels": 1}),
            Sent({"shop": AN_ID}, {"labels": 1}),
            id="the balance has enough",
        ),
        pytest.param(
            dict(peers=WITH_DESK, credits={LABELS: balance(5)}),
            refund("shop", "crm", "desk", spend={"labels": 1}),
            Sent({"shop": AN_ID, "crm": AN_ID, "desk": AN_ID}, {"labels": 3}),
            id="three targets are charged three times",
        ),
        pytest.param(dict(), refund(spend={"labels": 1}), Sent({"shop": AN_ID}, {}), id="the balance does not exist"),
        pytest.param(
            dict(credits={("shop", "labels"): balance(5)}),
            refund(spend={"labels": 1}),
            Sent({"shop": AN_ID}, {}),
            id="only the sender's own balance is spent from",
        ),
        pytest.param(
            dict(credits={LABELS: balance(0, refill=EVERY_30_S)}), refund(spend={"labels": 1}), Short(30), id="the balance is short"
        ),
        pytest.param(dict(credits={LABELS: balance(0)}), refund(spend={"labels": 1}), Short(None), id="a short balance that never refills"),
        pytest.param(
            dict(credits={LABELS: balance(5), STAMPS: balance(1, refill=EVERY_30_S)}),
            refund(spend={"labels": 1, "stamps": 2}),
            Short(30),
            id="several balances, one short",
        ),
        pytest.param(
            dict(credits={LABELS: balance(5, capacity=5, refill=EVERY_30_S)}),
            refund(spend={"labels": 6}),
            Short(None),
            id="more than the capacity is short for good",
        ),
        pytest.param(
            dict(peers=WITH_DESK, credits={LABELS: balance(5, capacity=5, refill=EVERY_30_S)}),
            refund("shop", "crm", "desk", spend={"labels": 2}),
            Short(None),
            id="three jobs asking more than the capacity in all",
        ),
        pytest.param(
            dict(), refund(spend={f"b{i}": 1 for i in range(101)}), Rejected("Spend from at most 100 balances."), id="101 balances to spend"
        ),
        pytest.param(dict(), refund(spend={"a" * 201: 1}), Rejected(BALANCE_RULE), id="a balance's name over 200 characters"),
        pytest.param(dict(), refund(spend={"": 1}), Rejected(BALANCE_RULE), id="an empty balance name"),
        pytest.param(dict(), refund(spend={"la\ud800": 1}), Rejected(BALANCE_RULE), id="a lone surrogate in a balance's name"),
        pytest.param(dict(), refund(spend={"labels": 0}), Rejected(AMOUNT_RULE), id="a spend of 0"),
        pytest.param(dict(), refund(spend={"labels": True}), Rejected(AMOUNT_RULE), id="a bool is not an amount"),
        pytest.param(dict(), refund(spend={"labels": 10**12 + 1}), Rejected(AMOUNT_RULE), id="a spend over 10**12"),
        pytest.param(dict(records=records(1000)), refund(), Full(), id="1,000 already waiting from this sender"),
        pytest.param(dict(records=records(10_000, sender="crm")), refund(), Full(), id="10,000 waiting for the receiver"),
        pytest.param(
            dict(records=records(1000, status=DELIVERED)),
            refund(),
            Sent({"shop": AN_ID}, {}),
            id="what is no longer waiting does not count",
        ),
        pytest.param(dict(peers=BILLING_DISABLED), refund(), Refused(), id="a sender disabled since its token was checked"),
        pytest.param(dict(peers=BILLING_CUT_OFF), refund(issued_at=NOW_S), Refused(), id="a token from the second of the cut-off"),
        pytest.param(dict(peers=BILLING_CUT_OFF), refund(issued_at=NOW_S + 1), Sent({"shop": AN_ID}, {}), id="a token after it"),
        pytest.param(dict(peers=PEERS[:1]), SendJobs("billing", ("shop",), "refund", PAYLOAD), Refused(), id="a sender that is gone"),
        pytest.param(
            dict(peers=SHOP_WITHDRAWN, keys={("billing", "k"): (FIRST, NOW_S - 60)}),
            refund(key="k"),
            Sent({"shop": "first"}, {}),
            id="the same key after the target withdrew its consent answers the first",
        ),
        pytest.param(
            dict(peers=SHOP_WITHDRAWN, keys={("billing", "k"): (FIRST, NOW_S - DAY)}),
            refund(key="k"),
            Unknown(),
            id="a key a day old is new, and consent is checked",
        ),
        pytest.param(dict(down=True), refund(), Unreachable(), id="the database is down"),
    ],
)
def test_send_jobs(given, when, then):
    assert controller(**given).send(when) == then


def test_a_job_an_app_sends_itself_reads_pending_with_no_attempt():
    relay = controller()
    sent = relay.send(SendJobs("shop", ("shop",), "print-label", PAYLOAD))
    id = sent.ids["shop"]
    assert relay.read(ReadDeliveries("shop", (id,))) == DeliveriesRead(
        (DeliveryView(id, JOB, "shop", "print-label", PENDING, 0, None, None),)
    )


def test_each_target_gets_a_job_of_its_own_with_the_one_payload():
    queue = FakeQueue()
    sent = controller(queue=queue).send(refund("shop", "crm", max_wait=60))
    assert sent.ids["shop"] != sent.ids["crm"]
    assert [(job.receiver, job.payload, job.expires_at) for job in queue.jobs.values()] == [
        ("shop", PAYLOAD, NOW_S + 60),
        ("crm", PAYLOAD, NOW_S + 60),
    ]


def test_one_bad_target_queues_nothing():
    queue = FakeQueue()
    assert controller(queue=queue).send(refund("shop", "nobody")) == Unknown()
    assert queue.rows == {}


def test_the_same_key_again_answers_the_first_and_queues_one_job():
    queue = FakeQueue()
    relay = controller(queue=queue)
    answers = [relay.send(refund(key="k")) for _ in range(2)]
    assert answers[0] == answers[1] == Sent({"shop": AN_ID}, {})
    assert len(queue.rows) == 1


def test_a_send_refused_as_short_queues_nothing_and_takes_nothing():
    queue = FakeQueue(credits={LABELS: balance(5), STAMPS: balance(1)})
    assert controller(queue=queue).send(refund(spend={"labels": 1, "stamps": 2})) == Short(None)
    assert (queue.rows, queue.credits) == ({}, {LABELS: balance(5), STAMPS: balance(1)})


def test_a_send_charges_the_sender_s_balance_and_queues_the_job():
    queue = FakeQueue(credits={LABELS: balance(5)})
    sent = controller(queue=queue).send(refund(spend={"labels": 2, "gone": 1}))
    assert (sent.charged, queue.credits[LABELS][0], list(queue.rows)) == ({"labels": 2}, 3, [sent.ids["shop"]])


def test_a_send_to_a_full_queue_takes_nothing():
    queue = FakeQueue(records(1000), credits={LABELS: balance(5)})
    assert controller(queue=queue).send(refund(spend={"labels": 1})) == Full()
    assert queue.credits[LABELS][0] == 5


def test_the_same_key_again_charges_nothing_more():
    queue = FakeQueue(credits={LABELS: balance(5)})
    relay = controller(queue=queue)
    answers = [relay.send(refund(key="k", spend={"labels": 1})) for _ in range(2)]
    assert answers[0] == answers[1] == Sent({"shop": AN_ID}, {"labels": 1})
    assert (len(queue.rows), queue.credits[LABELS][0]) == (1, 4)


def test_a_send_s_repr_never_shows_its_payload():
    assert "hunter2" not in repr(refund(payload='{"secret": "hunter2"}'))
