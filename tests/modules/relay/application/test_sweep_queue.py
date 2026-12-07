"""Use case: one dispatcher at a time writes the lines the API kept for it, expires what waited too long, cancels what
lost its consent, and forgets what is old."""

from dataclasses import fields, replace
from unittest.mock import Mock

import pytest

from app.modules.relay.application.ports.outcomes import Outcomes
from app.modules.relay.application.services import dispatch_service
from app.modules.relay.contract import (
    Attempt,
    Busy,
    CancelDeliveries,
    ClaimDeliveries,
    Claimed,
    DeliverAttempt,
    PublishEvent,
    SweepQueue,
    Swept,
    Unreachable,
)
from app.modules.relay.domain.delivery import (
    CANCELLED,
    DELIVERED,
    DELIVERING,
    EVENT,
    EXPIRED,
    FAILED,
    JOB,
    PENDING,
    Record,
    Skip,
    Subscription,
)
from tests.fakes.clock import FakeClock
from tests.fakes.relay import FakeCallbacks, FakeQueue, FakeSubscriptions
from tests.modules.relay.application.helpers import EVERY_30_S, PEERS, balance, controller, queued
from tests.modules.relay.builders import BILLING_URL, JOBS_URL, NOW, NOW_S, SHOP_ACCEPTS, SHOP_ENDPOINTS, a_peer, a_record, an_id, records

PAST = NOW_S
"""An expiry that has come."""
BILLING_DISABLED = (PEERS[0], a_peer("billing", disabled=True, accepts={}), PEERS[2])
SHOP_DISABLED = (a_peer(disabled=True), *PEERS[1:])
SHOP_TAKES_NO_REFUND_FROM_BILLING = (a_peer(accepts={**SHOP_ACCEPTS, "refund": ("billing", ())}), *PEERS[1:])
SHOP_TAKES_NO_REFUND = (a_peer(accepts={"print-label": ("jobs", ())}), *PEERS[1:])
SHOP_ENDPOINT_GONE = (a_peer(endpoints={"jobs": SHOP_ENDPOINTS["jobs"]}), *PEERS[1:])
MIXED = [
    queued(1),
    queued(2, attempts=1, due_at=NOW_S + 60),
    queued(3, receiver="crm"),
    queued(4, status=DELIVERING, attempts=1, lease=NOW_S + 30),
    queued(5, sender="shop", name="print-label"),
]
"""For shop from billing: one waiting its turn, one waiting for a retry; one for crm from billing; one in flight; one
that shop sent itself."""
BILLING_PUBLISHES = (PEERS[0], a_peer("billing", accepts={}, publishes={"refund": ("shop",)}), PEERS[2])
BILLING_STOPS_LISTING = (PEERS[0], a_peer("billing", accepts={}, publishes={"refund": ("crm",)}), PEERS[2])
HEARD = Subscription("billing", "refund", "shop", "jobs")
COPIES = [queued(1, kind=EVENT), queued(2, kind=EVENT)]
"""Two copies of `billing`'s event `refund` for `shop`."""


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(queued=[queued(1, expires_at=PAST)]), SweepQueue(), Swept(1, 0), id="a pending delivery past its expiry is expired"
        ),
        pytest.param(
            dict(queued=[queued(1, attempts=2, due_at=NOW_S + 300, expires_at=PAST)]),
            SweepQueue(),
            Swept(1, 0),
            id="one waiting for a retry is expired too",
        ),
        pytest.param(
            dict(queued=[queued(1, status=DELIVERING, attempts=1, lease=NOW_S + 30, expires_at=PAST)]),
            SweepQueue(),
            Swept(0, 0),
            id="one in flight is never expired",
        ),
        pytest.param(dict(queued=[queued(1, expires_at=NOW_S + 1)]), SweepQueue(), Swept(0, 0), id="one not yet past its expiry waits"),
        pytest.param(
            dict(queued=MIXED, peers=BILLING_DISABLED), SweepQueue(), Swept(0, 3), id="a disabled sender's pending jobs are cancelled"
        ),
        pytest.param(dict(queued=MIXED, peers=(PEERS[0], PEERS[2])), SweepQueue(), Swept(0, 3), id="a sender that is gone too"),
        pytest.param(
            dict(queued=MIXED, peers=SHOP_TAKES_NO_REFUND_FROM_BILLING),
            SweepQueue(),
            Swept(0, 2),
            id="jobs of a withdrawn from_apps entry are cancelled",
        ),
        pytest.param(
            dict(queued=MIXED, peers=SHOP_TAKES_NO_REFUND), SweepQueue(), Swept(0, 2), id="jobs of a removed job name are cancelled"
        ),
        pytest.param(
            dict(queued=MIXED, peers=SHOP_ENDPOINT_GONE), SweepQueue(), Swept(0, 2), id="jobs to a removed endpoint are cancelled"
        ),
        pytest.param(
            dict(queued=MIXED[:4], peers=SHOP_DISABLED), SweepQueue(), Swept(0, 0), id="a disabled receiver's jobs from others wait"
        ),
        pytest.param(dict(queued=MIXED), SweepQueue(), Swept(0, 0), id="nothing to do"),
        pytest.param(
            dict(queued=MIXED, peers=BILLING_DISABLED, sweep_busy=True), SweepQueue(), Busy(), id="another process holds the sweep"
        ),
        pytest.param(dict(queued=MIXED, down=True), SweepQueue(), Unreachable(), id="the database is down"),
        pytest.param(
            dict(queued=COPIES, peers=BILLING_PUBLISHES, subscribed=[HEARD]), SweepQueue(), Swept(0, 0), id="event copies with consent wait"
        ),
        pytest.param(
            dict(queued=COPIES, peers=BILLING_PUBLISHES),
            SweepQueue(),
            Swept(0, 2),
            id="copies whose subscription was removed are cancelled",
        ),
        pytest.param(
            dict(queued=COPIES, peers=BILLING_STOPS_LISTING, subscribed=[HEARD]),
            SweepQueue(),
            Swept(0, 2),
            id="copies whose subscriber was taken off the publisher's list are cancelled",
        ),
    ],
)
def test_sweep_queue(given, when, then):
    assert controller(**given).sweep(when) == then


def recorded(outcomes):
    """Every delivery the sweep recorded, in the order recorded."""
    return [record for call in outcomes.records.call_args_list for record in call.args[0]]


def test_each_expired_and_cancelled_delivery_is_recorded_once():
    queue, outcomes = (
        FakeQueue(queued=[queued(1, expires_at=PAST), queued(2), queued(3, sender="shop", name="print-label")]),
        Mock(spec=Outcomes),
    )
    controller(peers=BILLING_DISABLED, queue=queue, outcomes=outcomes).sweep(SweepQueue())
    assert [row.status for row in queue.rows.values()] == [EXPIRED, CANCELLED, PENDING]
    assert recorded(outcomes) == [queue.rows[an_id(1)], queue.rows[an_id(2)]]
    outcomes.record.assert_not_called()


def test_a_busy_sweep_changes_nothing():
    queue, outcomes = FakeQueue(queued=[queued(1, expires_at=PAST), queued(2)], sweep_busy=True), Mock(spec=Outcomes)
    before = dict(queue.rows)
    controller(peers=BILLING_DISABLED, queue=queue, outcomes=outcomes).sweep(SweepQueue())
    assert (queue.rows, queue.forgotten) == (before, [])
    outcomes.records.assert_not_called()


def test_a_second_sweep_changes_nothing_more():
    queue, outcomes = FakeQueue(queued=[queued(1, expires_at=PAST), queued(2)]), Mock(spec=Outcomes)
    relay = controller(peers=BILLING_DISABLED, queue=queue, outcomes=outcomes)
    assert [relay.sweep(SweepQueue()), relay.sweep(SweepQueue())] == [Swept(1, 1), Swept(0, 0)]
    assert len(recorded(outcomes)) == 2


def test_a_sweep_forgets_what_is_old():
    queue = FakeQueue()
    controller(queue=queue).sweep(SweepQueue())
    assert queue.forgotten == [NOW_S]


@pytest.mark.parametrize(
    "failing, made_final",
    [
        pytest.param("cancel_route", [1], id="expired ones, when cancelling fails"),
        pytest.param("refund_publications", [1, 2], id="expired and cancelled ones, when refunding publications fails"),
        pytest.param("forget", [1, 2], id="expired and cancelled ones, when forgetting fails"),
    ],
)
def test_what_a_failed_sweep_already_made_final_is_recorded(failing, made_final):
    queue, outcomes = FakeQueue(queued=[queued(1, expires_at=PAST), queued(2)], failing={failing}), Mock(spec=Outcomes)
    assert controller(peers=BILLING_DISABLED, queue=queue, outcomes=outcomes).sweep(SweepQueue()) == Unreachable()
    assert recorded(outcomes) == [queue.rows[an_id(n)] for n in made_final]


LABELS = ("billing", "labels")
PAID = {"labels": 2}


def test_what_expired_and_cancelled_jobs_spent_is_given_back_once():
    queue = FakeQueue(
        queued=[queued(1, expires_at=PAST, spent=PAID), queued(2, sender="shop", name="print-label", spent=PAID)],
        credits={LABELS: balance(5), ("shop", "labels"): balance(5)},
    )
    relay = controller(peers=(a_peer(accepts={}), *PEERS[1:]), queue=queue)
    assert [relay.sweep(SweepQueue()), relay.sweep(SweepQueue())] == [Swept(1, 1), Swept(0, 0)]
    assert (queue.credits[LABELS][0], queue.credits["shop", "labels"][0]) == (7, 7)


def test_a_refund_never_passes_capacity_and_one_to_a_deleted_balance_is_dropped():
    queue = FakeQueue(queued=[queued(1, expires_at=PAST, spent={"labels": 2, "gone": 1})], credits={LABELS: balance(9)})
    controller(queue=queue).sweep(SweepQueue())
    assert queue.credits == {LABELS: balance(10)}


@pytest.mark.parametrize(
    "first, refunded",
    [
        pytest.param(PENDING, 7, id="every copy cancelled: the publication is given back once"),
        pytest.param(FAILED, 7, id="one failed, one cancelled: given back once"),
        pytest.param(DELIVERED, 5, id="one delivered: nothing is given back"),
        pytest.param(DELIVERING, 5, id="one still in flight: nothing yet"),
    ],
)
def test_a_publication_is_given_back_only_when_every_copy_is_final_and_none_was_delivered(first, refunded):
    copies = [queued(1, kind=EVENT, status=first, publication="p1"), queued(2, kind=EVENT, publication="p1")]
    queue = FakeQueue(queued=copies, credits={LABELS: balance(5)}, paid={"p1": ("billing", PAID)})
    relay = controller(peers=BILLING_PUBLISHES, queue=queue)
    relay.sweep(SweepQueue())
    relay.sweep(SweepQueue())
    assert queue.credits[LABELS][0] == refunded


def test_publications_are_given_back_before_anything_is_forgotten():
    queue = FakeQueue(queued=[queued(1, kind=EVENT, status=FAILED, publication="p1")], paid={"p1": ("billing", PAID)})
    controller(queue=queue).sweep(SweepQueue())
    assert queue.steps[-2:] == ["refund_publications", "forget"]


def test_a_publication_none_of_whose_copies_is_left_is_not_given_back():
    queue = FakeQueue(credits={LABELS: balance(5)}, paid={"p1": ("billing", PAID)})
    controller(queue=queue).sweep(SweepQueue())
    assert queue.credits[LABELS][0] == 5


HOOKS = ("shop", "hooks")
"""The receiver's balance that paces its endpoint `billing`, where `refund` from `billing` arrives."""


def test_a_paced_delivery_that_waits_past_its_max_wait_expires():
    clock = FakeClock(NOW)
    queue = FakeQueue(queued=[queued(1, expires_at=NOW_S + 20)], credits={HOOKS: balance(0, refill=EVERY_30_S)})
    relay = controller(queue=queue, clock=clock)
    assert relay.claim(ClaimDeliveries(20)) == Claimed(())
    clock.advance(20)
    assert (relay.sweep(SweepQueue()), relay.claim(ClaimDeliveries(20))) == (Swept(1, 0), Claimed(()))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == (EXPIRED, 0)


def test_a_disabled_sender_s_pending_deliveries_are_cancelled_and_refunded():
    paid = [replace(one, spent=PAID) if one.status == PENDING and one.job.sender == "billing" else one for one in MIXED]
    queue = FakeQueue(queued=paid, credits={LABELS: balance(2)})
    assert controller(peers=BILLING_DISABLED, queue=queue).sweep(SweepQueue()) == Swept(0, 3)
    assert [row.status for row in queue.rows.values()] == [CANCELLED, CANCELLED, CANCELLED, DELIVERING, PENDING]
    assert queue.credits[LABELS][0] == 8


def test_a_secret_renewal_cancels_nothing_a_delivery_accepted_before_the_cut_off_is_still_claimed():
    renewed = (PEERS[0], a_peer("billing", cut_off=NOW_S, accepts={}), PEERS[2])
    queue = FakeQueue(queued=[queued(1)])
    relay = controller(peers=renewed, queue=queue)
    assert relay.sweep(SweepQueue()) == Swept(0, 0)
    assert [one.id for one in relay.claim(ClaimDeliveries(20)).attempts] == [an_id(1)]


def test_a_disabled_receiver_s_deliveries_wait_and_expire_as_usual():
    clock = FakeClock(NOW)
    queue = FakeQueue(queued=[queued(1, expires_at=NOW_S + 60)], disabled={"shop"})
    relay = controller(peers=SHOP_DISABLED, queue=queue, clock=clock)
    assert (relay.sweep(SweepQueue()), relay.claim(ClaimDeliveries(20))) == (Swept(0, 0), Claimed(()))
    assert (queue.rows[an_id(1)].status, queue.rows[an_id(1)].attempts) == (PENDING, 0)
    clock.advance(60)
    assert relay.sweep(SweepQueue()) == Swept(1, 0)
    assert queue.rows[an_id(1)].status == EXPIRED


def test_a_disabled_app_s_balances_and_subscriptions_are_kept():
    held = Subscription("crm", "refund", "shop", "jobs")
    queue, subscriptions = FakeQueue(credits={HOOKS: balance(4)}, disabled={"shop"}), FakeSubscriptions([held])
    relay = controller(peers=SHOP_DISABLED, queue=queue, subscriptions=subscriptions)
    relay.sweep(SweepQueue())
    relay.claim(ClaimDeliveries(20))
    assert (queue.credits, subscriptions.of("shop")) == ({HOOKS: balance(4)}, (held,))


def test_every_final_status_is_recorded_once_for_both_apps_and_never_the_payload():
    """One delivery reaches each final status: delivered and failed by an attempt, expired and cancelled by the sweep.
    Each is recorded once, as a `Record`, which has no field for the payload."""
    secret = '{"marker": "never-logged"}'
    queue = FakeQueue(
        queued=[
            queued(1, status=DELIVERING, attempts=1, lease=NOW_S + 30, payload=secret),
            queued(2, receiver="crm", status=DELIVERING, attempts=6, lease=NOW_S + 30, payload=secret),
            queued(3, expires_at=PAST, payload=secret),
            queued(4, sender="crm", payload=secret),
        ]
    )
    outcomes = Mock(spec=Outcomes)
    relay = controller(queue=queue, outcomes=outcomes, callbacks=FakeCallbacks({BILLING_URL: 204, JOBS_URL: 500}))
    relay.deliver(DeliverAttempt(Attempt(an_id(1), "shop", 1, BILLING_URL, "token", secret, NOW_S + 60, JOB, "billing", "refund")))
    relay.deliver(DeliverAttempt(Attempt(an_id(2), "crm", 6, JOBS_URL, "token", secret, NOW_S + 60, JOB, "billing", "refund")))
    relay.sweep(SweepQueue())
    calls = outcomes.record.call_args_list
    assert all(len(call.args) == 1 and not call.kwargs and isinstance(call.args[0], Record) for call in calls)
    every = [call.args[0] for call in calls] + recorded(outcomes)
    assert [(one.id, one.status) for one in every] == [
        (an_id(1), DELIVERED),
        (an_id(2), FAILED),
        (an_id(3), EXPIRED),
        (an_id(4), CANCELLED),
    ]
    assert all(isinstance(one, Record) for one in every)
    assert [(one.sender, one.receiver) for one in every] == [("billing", "shop"), ("billing", "crm"), ("billing", "shop"), ("crm", "shop")]
    assert "payload" not in {field.name for field in fields(Record)}
    assert "never-logged" not in repr(calls) + repr(outcomes.records.call_args_list)


def test_the_sweep_expires_and_cancels_in_steps_each_recorded_in_one_call():
    """Two rows a step: five expired in three steps, three cancelled in two, each step's records in one call."""
    stale = [queued(n, expires_at=PAST) for n in range(1, 6)]
    lost = [queued(n, sender="crm", receiver="shop") for n in range(6, 9)]
    queue, outcomes = FakeQueue(queued=[*stale, *lost], step=2), Mock(spec=Outcomes)
    assert controller(peers=(PEERS[0], PEERS[1]), queue=queue, outcomes=outcomes).sweep(SweepQueue()) == Swept(5, 3)
    assert [len(call.args[0]) for call in outcomes.records.call_args_list] == [2, 2, 1, 2, 1]
    assert queue.steps.count("expire") == 4
    assert queue.steps.count("cancel_route") == 3
    outcomes.record.assert_not_called()


SHOP_PUBLISHES = (a_peer(publishes={"order-shipped": ("crm",)}), *PEERS[1:])
TO_CRM = Subscription("shop", "order-shipped", "crm", "jobs")


def test_the_sweep_writes_once_the_lines_a_cancel_and_a_publish_s_skip_left_for_it():
    """The request kept them with its change and wrote none; the dispatcher writes them, and not a second time."""
    queue, outcomes = FakeQueue([*records(2), a_record(3, receiver="crm")], most_waiting=1), Mock(spec=Outcomes)
    relay = controller(peers=SHOP_PUBLISHES, queue=queue, outcomes=outcomes, subscribed=[TO_CRM])
    relay.cancel(CancelDeliveries("billing", (an_id(1), an_id(2))))
    published = relay.publish(PublishEvent("shop", "order-shipped", "{}"))
    assert outcomes.mock_calls == []
    relay.sweep(SweepQueue())
    relay.sweep(SweepQueue())
    outcomes.records.assert_called_once_with((a_record(1, status=CANCELLED), a_record(2, status=CANCELLED)))
    outcomes.skipped.assert_called_once_with((Skip(published.id, "shop", "order-shipped", ("crm",)),))


def test_the_lines_kept_are_written_500_at_a_time():
    queue, outcomes = FakeQueue(), Mock(spec=Outcomes)
    for start in range(1, 1201, 100):
        queue.rows.update({record.id: record for record in records(100, start=start)})
        controller(queue=queue).cancel(CancelDeliveries("billing", tuple(an_id(n) for n in range(start, start + 100))))
    controller(queue=queue, outcomes=outcomes).sweep(SweepQueue())
    assert [len(call.args[0]) for call in outcomes.records.call_args_list] == [500, 500, 200]
    outcomes.skipped.assert_not_called()


def test_a_sweep_writes_no_more_lines_than_may_be_kept_and_leaves_the_rest_to_the_next(monkeypatch):
    monkeypatch.setattr(dispatch_service, "LINES_A_STEP", 2)
    monkeypatch.setattr(dispatch_service, "MOST_LINES_KEPT", 4)
    queue, outcomes = FakeQueue(records(5)), Mock(spec=Outcomes)
    relay = controller(queue=queue, outcomes=outcomes)
    relay.cancel(CancelDeliveries("billing", tuple(an_id(n) for n in range(1, 6))))
    relay.sweep(SweepQueue())
    assert [len(call.args[0]) for call in outcomes.records.call_args_list] == [2, 2]
    relay.sweep(SweepQueue())
    assert [len(call.args[0]) for call in outcomes.records.call_args_list] == [2, 2, 1]


def test_a_busy_sweep_writes_no_line_and_leaves_them_kept():
    queue, outcomes = FakeQueue(records(1), sweep_busy=True), Mock(spec=Outcomes)
    relay = controller(queue=queue, outcomes=outcomes)
    relay.cancel(CancelDeliveries("billing", (an_id(1),)))
    assert (relay.sweep(SweepQueue()), outcomes.mock_calls, queue.kept) == (Busy(), [], [an_id(1)])


def test_the_lines_kept_are_written_before_the_sweep_s_other_steps_so_a_later_failure_loses_none():
    queue, outcomes = FakeQueue(records(1), failing={"expire"}), Mock(spec=Outcomes)
    relay = controller(queue=queue, outcomes=outcomes)
    relay.cancel(CancelDeliveries("billing", (an_id(1),)))
    assert relay.sweep(SweepQueue()) == Unreachable()
    outcomes.records.assert_called_once_with((a_record(1, status=CANCELLED),))


def test_lines_that_cannot_be_taken_are_left_kept_and_the_sweep_is_unreachable():
    queue, outcomes = FakeQueue(records(1), failing={"lines"}), Mock(spec=Outcomes)
    relay = controller(queue=queue, outcomes=outcomes)
    relay.cancel(CancelDeliveries("billing", (an_id(1),)))
    assert (relay.sweep(SweepQueue()), outcomes.mock_calls, queue.kept) == (Unreachable(), [], [an_id(1)])
