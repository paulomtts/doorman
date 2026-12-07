from contextlib import contextmanager

import pytest
from sqlalchemy import event
from sqlalchemy.dialects import postgresql
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import QueuePool
from sqlmodel import SQLModel, create_engine, insert, select

from app.kernel.errors import Unavailable
from app.kernel.logic.refill import MICRO
from app.kernel.refill import STEADY, Refill
from app.modules.relay.adapters import db_queue
from app.modules.relay.adapters.db_queue import DbQueue
from app.modules.relay.application.ports.queue import Accepted, Lines, Publication
from app.modules.relay.domain.delivery import (
    CANCELLED,
    DELIVERED,
    DELIVERING,
    EVENT,
    EXPIRED,
    FAILED,
    JOB,
    LEASE,
    PENDING,
    Record,
    Skip,
    Waiting,
)
from app.modules.relay.domain.errors import CreditsShort, QueueFull
from app.modules.relay.domain.values import PublicationId
from app.platform.sql import Session, open_engine
from app.platform.sql.tables.apps import AppRow
from app.platform.sql.tables.credits import BalanceRow, CreditKeyRow
from app.platform.sql.tables.relay import DeliveryRow, LineRow, PublicationRow
from tests.modules.relay.builders import NOW_S, a_job, an_id

DAY = 24 * 60 * 60
PAYLOAD = '{"order": 42}'


def a_queue():
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return DbQueue(engine)


def put(queue, *rows):
    """Writes delivery rows as they would stand, each a dict over `a_row`'s defaults."""
    with Session(queue._engine) as session:
        session.connection().execute(insert(DeliveryRow), [a_row(**row) for row in rows])
        session.commit()


def a_row(number=1, sender="billing", receiver="shop", status=PENDING, attempts=0, accepted_at=NOW_S, **fields):
    row = dict(
        id=an_id(number),
        kind=JOB,
        sender=sender,
        receiver=receiver,
        name="refund",
        publication_id=None,
        payload=PAYLOAD,
        status=status,
        attempts=attempts,
        http_status=None,
        accepted_at=accepted_at,
        expires_at=NOW_S + 3600,
        due_at=NOW_S if status == PENDING else None,
        lease_until=None,
        finished_at=None,
        key=None,
        spent=None,
        refunded=False,
    )
    return row | fields


def many(count, start=1, **fields):
    return [dict(number=number, **fields) for number in range(start, start + count)]


def row(queue, number):
    with Session(queue._engine) as session:
        return session.get(DeliveryRow, an_id(number))


def an_app(queue, name, disabled=False):
    with Session(queue._engine) as session:
        session.add(AppRow(id=name, definition={}, client_uuid="u", service_account_id="a", store_id="s", model_id="m", disabled=disabled))
        session.commit()


def a_record(number=1, status=PENDING, attempts=0, http_status=None, receiver="shop", sender="billing"):
    return Record(an_id(number), JOB, sender, receiver, "refund", status, attempts, http_status, None)


def test_accept_writes_one_row_for_each_target_and_returns_them_by_receiver():
    queue = a_queue()
    accepted = queue.accept((a_job(1), a_job(2, receiver="crm", expires_at=NOW_S + 60)), "k", {}, NOW_S)
    assert accepted == Accepted({"shop": an_id(1), "crm": an_id(2)}, {})
    written = row(queue, 2)
    assert (written.status, written.attempts, written.accepted_at, written.due_at, written.expires_at) == (
        PENDING,
        0,
        NOW_S,
        NOW_S,
        NOW_S + 60,
    )
    assert (written.sender, written.receiver, written.name, written.kind, written.key, written.payload) == (
        "billing",
        "crm",
        "refund",
        JOB,
        "k",
        PAYLOAD,
    )
    assert (written.lease_until, written.finished_at, written.publication_id, written.refunded) == (None, None, None, False)


def test_the_same_key_within_a_day_returns_the_first_rows():
    queue = a_queue()
    first = queue.accept((a_job(1), a_job(2, receiver="crm")), "k", {}, NOW_S)
    again = queue.accept((a_job(3),), "k", {}, NOW_S + DAY - 1)
    assert again == first == queue.answered("billing", "k", NOW_S + DAY - 1)
    assert row(queue, 3) is None


def test_a_key_is_the_sender_s_own():
    queue = a_queue()
    queue.accept((a_job(1),), "k", {}, NOW_S)
    assert queue.answered("crm", "k", NOW_S) is None
    assert queue.accept((a_job(2, sender="crm"),), "k", {}, NOW_S) == Accepted({"shop": an_id(2)}, {})


def test_a_key_older_than_a_day_is_new():
    queue = a_queue()
    queue.accept((a_job(1),), "k", {}, NOW_S)
    assert queue.answered("billing", "k", NOW_S + DAY) is None
    assert queue.accept((a_job(2),), "k", {}, NOW_S + DAY) == Accepted({"shop": an_id(2)}, {})
    assert (row(queue, 1).key, row(queue, 2).key) == (None, "k")


def test_a_key_two_requests_send_at_once_makes_one_set_of_jobs(monkeypatch):
    """The other request wrote its rows after this one looked the key up: the unique index refuses this insert, which is
    rolled back, and the other's answer is returned."""
    queue = a_queue()
    first = queue.accept((a_job(1),), "k", {}, NOW_S)
    looked_up = []
    answered = queue._answered

    def missed_once(session, sender, key, now):
        looked_up.append(key)
        return None if len(looked_up) == 1 else answered(session, sender, key, now)

    monkeypatch.setattr(queue, "_answered", missed_once)
    assert queue.accept((a_job(2),), "k", {}, NOW_S + 1) == first
    assert (row(queue, 2), len(looked_up)) == (None, 2)


def test_a_send_locks_its_key_then_its_receivers_in_name_order(monkeypatch):
    queue, taken = a_queue(), []
    monkeypatch.setattr(db_queue, "xact_lock", lambda session, key: taken.append(key))
    queue.accept((a_job(1, receiver="shop"), a_job(2, receiver="crm")), "k", {}, NOW_S)
    assert taken == ["send:billing:k", "queue:crm", "queue:shop"]


@pytest.mark.parametrize(
    "rows, full",
    [
        pytest.param(many(999), False, id="999 waiting from this sender"),
        pytest.param(many(1000), True, id="1,000 waiting from this sender"),
        pytest.param(many(999) + many(5, start=1000, status=DELIVERED), False, id="final rows do not count"),
        pytest.param(many(999) + many(5, start=1000, status=DELIVERING), False, id="rows in flight do not count"),
        pytest.param(many(1000, receiver="crm"), False, id="another receiver's rows do not count"),
        pytest.param(many(9999, sender="crm"), False, id="9,999 waiting for the receiver from others"),
        pytest.param(many(10_000, sender="crm"), True, id="10,000 waiting for the receiver from others"),
    ],
)
def test_the_caps_count_only_what_is_waiting(rows, full):
    queue = a_queue()
    put(queue, *rows)
    if full:
        with pytest.raises(QueueFull):
            queue.accept((a_job(20_000),), "k", {}, NOW_S)
        assert (row(queue, 20_000), queue.answered("billing", "k", NOW_S)) == (None, None)
    else:
        assert queue.accept((a_job(20_000),), "k", {}, NOW_S) == Accepted({"shop": an_id(20_000)}, {})


def test_one_full_receiver_refuses_the_whole_send():
    queue = a_queue()
    put(queue, *many(1000, receiver="crm"))
    with pytest.raises(QueueFull):
        queue.accept((a_job(20_000), a_job(20_001, receiver="crm")), None, {}, NOW_S)
    assert row(queue, 20_000) is None


def test_a_payload_is_stored_and_read_back_byte_for_byte():
    queue = a_queue()
    payload = '{"name": "ação ✓"}'
    queue.accept((a_job(1, payload=payload),), None, {}, NOW_S)
    with queue.claiming("shop", NOW_S) as claiming:
        (job,) = claiming.candidates(4)
    assert job.payload.encode() == payload.encode()
    assert job == Waiting(an_id(1), JOB, "billing", "shop", "refund", payload, NOW_S + 3600)


def test_get_returns_only_what_the_sender_sent():
    queue = a_queue()
    put(queue, dict(number=1), dict(number=2, sender="crm"), dict(number=3, status=DELIVERED, attempts=1, http_status=204))
    assert queue.get("billing", (an_id(3), an_id(2), an_id(1), an_id(9))) == (a_record(3, DELIVERED, 1, 204), a_record(1))


def test_page_lists_in_id_order_after_an_id_by_status_and_publication():
    queue = a_queue()
    put(queue, *many(102), dict(number=200, sender="crm"), dict(number=201, status=FAILED), dict(number=202, publication_id="p"))
    assert [record.id for record in queue.page("billing", None, None, None)] == [an_id(n) for n in range(1, 102)]
    assert [record.id for record in queue.page("billing", None, None, an_id(100))] == [an_id(101), an_id(102), an_id(201), an_id(202)]
    assert [record.id for record in queue.page("billing", FAILED, None, None)] == [an_id(201)]
    assert queue.page("billing", None, "p", None) == (Record(an_id(202), JOB, "billing", "shop", "refund", PENDING, 0, None, "p"),)


def test_a_sender_cancels_only_its_own_pending_rows_once():
    queue = a_queue()
    put(queue, dict(number=1), dict(number=2, sender="crm"), dict(number=3, status=DELIVERING, attempts=1, lease_until=NOW_S + 60))
    ids = (an_id(1), an_id(2), an_id(3))
    assert queue.cancel("billing", ids, NOW_S + 5) == (a_record(1, CANCELLED),)
    assert queue.cancel("billing", ids, NOW_S + 6) == ()
    assert (row(queue, 1).finished_at, row(queue, 1).due_at) == (NOW_S + 5, None)
    assert (row(queue, 2).status, row(queue, 3).status) == (PENDING, DELIVERING)


def test_a_cancel_and_a_claim_cannot_both_win():
    queue = a_queue()
    put(queue, dict(number=1), dict(number=2))
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.take((an_id(1),), NOW_S) == {an_id(1): 1}
    assert queue.cancel("billing", (an_id(1),), NOW_S) == ()
    assert queue.cancel("billing", (an_id(2),), NOW_S) == (a_record(2, CANCELLED),)
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.take((an_id(2),), NOW_S) == {}
        assert claiming.cancel((an_id(1),)) == ()
    assert (row(queue, 1).status, row(queue, 2).status) == (DELIVERING, CANCELLED)


def test_take_starts_an_attempt_and_clears_the_retry_time():
    queue = a_queue()
    put(queue, dict(number=1, attempts=2, due_at=NOW_S - 10))
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.take((an_id(1),), NOW_S + 7) == {an_id(1): 3}
    taken = row(queue, 1)
    assert (taken.status, taken.attempts, taken.lease_until, taken.due_at, taken.finished_at) == (
        DELIVERING,
        3,
        NOW_S + 7 + LEASE,
        None,
        None,
    )


def test_take_passes_over_what_expired_by_then_and_another_receiver_s_rows():
    queue = a_queue()
    put(queue, dict(number=1, expires_at=NOW_S + 5), dict(number=2, receiver="crm"))
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.take((an_id(1), an_id(2)), NOW_S + 5) == {}
    assert (row(queue, 1).status, row(queue, 2).status) == (PENDING, PENDING)


def test_candidates_are_the_receiver_s_due_rows_oldest_first_up_to_the_limit():
    queue = a_queue()
    put(
        queue,
        dict(number=1, accepted_at=NOW_S - 1),
        dict(number=2, accepted_at=NOW_S - 3),
        dict(number=3, accepted_at=NOW_S - 2),
        dict(number=4, accepted_at=NOW_S - 9, due_at=NOW_S + 1),
        dict(number=5, accepted_at=NOW_S - 9, expires_at=NOW_S),
        dict(number=6, accepted_at=NOW_S - 9, receiver="crm"),
        dict(number=7, accepted_at=NOW_S - 9, status=DELIVERING, lease_until=NOW_S + 60),
    )
    with queue.claiming("shop", NOW_S) as claiming:
        assert [job.id for job in claiming.candidates(2)] == [an_id(2), an_id(3)]
        assert [job.id for job in claiming.candidates(9)] == [an_id(2), an_id(3), an_id(1)]
        assert claiming.in_flight() == 1
        assert [job.id for job in claiming.candidates(2, passed=(an_id(2),))] == [an_id(3), an_id(1)]


def test_a_claim_cancels_what_it_names_and_marks_it_final():
    queue = a_queue()
    put(queue, dict(number=1), dict(number=2, receiver="crm"))
    with queue.claiming("shop", NOW_S + 3) as claiming:
        assert claiming.cancel((an_id(1), an_id(2))) == (a_record(1, CANCELLED),)
    assert (row(queue, 1).finished_at, row(queue, 1).due_at, row(queue, 2).status) == (NOW_S + 3, None, PENDING)


def test_put_back_fails_the_sixth_attempt():
    queue = a_queue()
    put(
        queue,
        dict(number=1, status=DELIVERING, attempts=6, lease_until=NOW_S),
        dict(number=2, status=DELIVERING, attempts=5, lease_until=NOW_S - 1),
        dict(number=3, status=DELIVERING, attempts=6, lease_until=NOW_S + 1),
        dict(number=4, receiver="crm", status=DELIVERING, attempts=6, lease_until=NOW_S),
    )
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.put_back() == (a_record(1, FAILED, 6),)
        assert claiming.in_flight() == 1
    failed, back = row(queue, 1), row(queue, 2)
    assert (failed.finished_at, failed.lease_until, failed.due_at) == (NOW_S, None, None)
    assert (back.status, back.attempts, back.due_at, back.lease_until, back.finished_at) == (PENDING, 5, NOW_S, None, None)
    assert (row(queue, 3).status, row(queue, 4).status) == (DELIVERING, DELIVERING)


def test_put_back_passes_over_the_rows_another_transaction_holds(monkeypatch):
    """A lapsed lease another transaction holds is being changed by it: the claim passes over it rather than wait, so
    one held row never stalls a claim round. Only Postgres honours SKIP LOCKED; here the statement is looked at."""
    queue, statements = a_queue(), []
    put(
        queue,
        dict(number=1, status=DELIVERING, attempts=6, lease_until=NOW_S),
        dict(number=2, status=DELIVERING, attempts=1, lease_until=NOW_S),
    )
    monkeypatch.setattr(db_queue, "_in_order", lambda *rest: pytest.fail("put_back waits for a row lock"))
    real_free = db_queue._free
    monkeypatch.setattr(db_queue, "_free", lambda *rest: statements.append(rest) or real_free(*rest))
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.put_back() == (a_record(1, FAILED, 6),)
    assert (len(statements), row(queue, 2).status) == (2, PENDING)


def test_a_sixth_attempt_held_while_put_back_would_fail_it_is_never_tried_a_seventh_time(monkeypatch):
    """Another transaction holds the row while the first statement looks for it and has let it go by the second: this
    claim leaves it in flight, and the next one fails it. Only Postgres honours SKIP LOCKED; here the first statement is
    made to pass over the row."""
    queue, held, real_free = a_queue(), [an_id(1)], db_queue._free
    put(queue, dict(number=1, **IN_FLIGHT))

    def free(table, *conditions):
        passed_over = [held.pop()] if held else []
        return real_free(table, *conditions, table.id.not_in(passed_over))

    monkeypatch.setattr(db_queue, "_free", free)
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.put_back() == ()
        assert claiming.take(tuple(job.id for job in claiming.candidates(4)), NOW_S) == {}
    assert (row(queue, 1).status, row(queue, 1).attempts) == (DELIVERING, 6)
    with queue.claiming("shop", NOW_S + 1) as claiming:
        assert claiming.put_back() == (a_record(1, FAILED, 6),)


def test_a_claim_another_dispatcher_holds_yields_nothing(monkeypatch):
    queue = a_queue()
    asked = []
    monkeypatch.setattr(db_queue, "try_xact_lock", lambda session, key: asked.append(key) or False)
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming is None
    assert asked == ["claim:shop"]


def test_a_claim_that_raises_changes_nothing():
    queue = a_queue()
    put(queue, dict(number=1))

    def claim_then_fail():
        with queue.claiming("shop", NOW_S) as claiming:
            claiming.take((an_id(1),), NOW_S)
            raise RuntimeError

    with pytest.raises(RuntimeError):
        claim_then_fail()
    assert (row(queue, 1).status, row(queue, 1).attempts) == (PENDING, 0)


def test_paces_reads_what_the_receiver_s_balances_hold_without_locking_them():
    queue, statements = a_queue(), []
    a_balance(queue, name="a", app="shop", amount=2, refill=Refill(STEADY, 1, 30))
    a_balance(queue, name="b", app="shop", amount=-3, refill=Refill(STEADY, 1, 30))
    a_balance(queue, name="c", app="shop", amount=4, capacity=4)
    a_balance(queue, name="d", app="shop", amount=1, capacity=1, refill=Refill(STEADY, 1, 2))
    a_balance(queue, name="a", app="billing", amount=9)
    event.listen(queue._engine, "before_cursor_execute", lambda conn, cursor, statement, *rest: statements.append(statement))
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.paces(("a", "b", "c", "d", "gone")) == {"a": (2, 30), "b": (0, 120), "c": (4, None), "d": (1, 2)}
    assert [statement for statement in statements if "FROM balances" in statement and "FOR UPDATE" in statement] == []
    assert amounts(queue)[("shop", "a")] == 2


def test_wait_routes_waits_every_due_pending_row_of_those_jobs_and_events_to_the_receiver_only():
    """Jobs by name from any sender, copies by publisher and event; those passed over and those due later keep their
    time."""
    queue = a_queue()
    put(
        queue,
        dict(number=1, accepted_at=NOW_S - 9),
        dict(number=2, sender="crm"),
        dict(number=3, attempts=1, due_at=NOW_S + 300),
        dict(number=4, status=DELIVERING, attempts=1, lease_until=NOW_S + 60, due_at=None),
        dict(number=5),
        dict(number=6, name="print-label"),
        dict(number=7, receiver="crm"),
        dict(number=8, kind=EVENT),
        dict(number=9, kind=EVENT, sender="crm", name="notice"),
        dict(number=10, kind=EVENT, name="notice"),
    )
    with queue.claiming("shop", NOW_S) as claiming:
        claiming.candidates(1)
        claiming.wait_routes(("refund",), (("crm", "notice"),), NOW_S + 30, (an_id(5),))
    waited = [NOW_S + 30, NOW_S + 30, NOW_S + 300, None, NOW_S, NOW_S, NOW_S, NOW_S, NOW_S + 30, NOW_S]
    assert [row(queue, n).due_at for n in range(1, 11)] == waited
    assert [(row(queue, n).status, row(queue, n).attempts) for n in (1, 2, 9)] == [(PENDING, 0)] * 3


def test_rest_waits_every_due_pending_row_of_the_receiver_only():
    queue = a_queue()
    put(
        queue,
        dict(number=1),
        dict(number=2, kind=EVENT, name="notice"),
        dict(number=3, attempts=1, due_at=NOW_S + 300),
        dict(number=4, status=DELIVERING, attempts=1, lease_until=NOW_S + 60, due_at=None),
        dict(number=5, receiver="crm"),
    )
    with queue.claiming("shop", NOW_S) as claiming:
        claiming.rest(NOW_S + 60)
    assert [row(queue, n).due_at for n in range(1, 6)] == [NOW_S + 60, NOW_S + 60, NOW_S + 300, None, NOW_S]
    assert queue.due(NOW_S, 100) == ("crm",)


def test_wait_leaves_a_candidate_pending_with_its_attempts_but_due_later():
    queue = a_queue()
    put(
        queue,
        dict(number=1, attempts=2, due_at=NOW_S - 5),
        dict(number=2, receiver="crm"),
        dict(number=3, status=CANCELLED, finished_at=NOW_S),
    )
    with queue.claiming("shop", NOW_S) as claiming:
        claiming.candidates(4)
        for number in (1, 2, 3):
            claiming.wait(an_id(number), NOW_S + 30)
    waited = row(queue, 1)
    assert (waited.status, waited.attempts, waited.due_at, waited.lease_until, waited.finished_at) == (PENDING, 2, NOW_S + 30, None, None)
    assert (row(queue, 2).due_at, row(queue, 3).due_at) == (NOW_S, None)


@pytest.mark.parametrize(
    "balances, names, waits, left",
    [
        pytest.param([dict(amount=2)], ("hooks", "hooks"), (0, 0), 0, id="one is taken for each name"),
        pytest.param(
            [dict(amount=2, refill=Refill(STEADY, 1, 30))], ("hooks",) * 3, (0, 0, 30), 0, id="short: the seconds until it holds one"
        ),
        pytest.param([dict(amount=0)], ("hooks",), (None,), 0, id="short, never refilling"),
        pytest.param([dict(amount=4, capacity=4)], ("other",), (0,), 4, id="no such balance: no pacing"),
    ],
)
def test_paced_takes_one_for_each_name_from_the_receiver_s_own_balance(balances, names, waits, left):
    queue = a_queue()
    for held in balances:
        a_balance(queue, **{"name": "hooks", "app": "shop"} | held)
    a_balance(queue, name="hooks", app="billing", amount=5)
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.paced(names) == waits
    assert amounts(queue) == {("shop", "hooks"): left, ("billing", "hooks"): 5}


def test_a_claim_locks_its_balances_once_by_app_and_name_its_own_refunds_among_them(monkeypatch):
    """What the claim made final is given back, and the paces taken, in one walk by app and then name: every balance
    is locked once, and none after one that sorts later. Nothing more is given as the claim ends."""
    queue, done = a_queue(), []
    for app, name, amount in (("billing", "z", 0), ("crm", "a", 0), ("shop", "b", 1), ("shop", "m", 0), ("shop", "x", 1)):
        a_balance(queue, name=name, app=app, amount=amount)
    put(
        queue,
        dict(number=1, sender="billing", spent={"z": 1}, **IN_FLIGHT),
        dict(number=2, sender="crm", spent={"a": 1}),
        dict(number=3, sender="shop", spent={"m": 1}),
        dict(number=4),
    )
    real_take, real_give = db_queue.take, db_queue.give

    def take(session, app, wanted, now, skip_missing):
        done.append(("take", app, tuple(wanted)))
        return real_take(session, app, wanted, now, skip_missing=skip_missing)

    def give(session, app, owed, now, skip_missing):
        done.append(("give", app, tuple(owed)))
        return real_give(session, app, owed, now, skip_missing=skip_missing)

    monkeypatch.setattr(db_queue, "take", take)
    monkeypatch.setattr(db_queue, "give", give)
    with queue.claiming("shop", NOW_S + 1) as claiming:
        claiming.put_back()
        claiming.candidates(4)
        claiming.cancel((an_id(2), an_id(3)))
        assert claiming.paced(("x", "b", "x")) == (0, 0, None)
    assert done == [
        ("give", "billing", ("z",)),
        ("give", "crm", ("a",)),
        ("take", "shop", ("b",)),
        ("give", "shop", ("m",)),
        ("take", "shop", ("x",)),
        ("take", "shop", ("x",)),
    ]
    assert amounts(queue) == {("billing", "z"): 1, ("crm", "a"): 1, ("shop", "b"): 0, ("shop", "m"): 1, ("shop", "x"): 0}
    assert [row(queue, n).refunded for n in (1, 2, 3)] == [True, True, True]


def test_a_paced_claim_whose_commit_fails_takes_no_credit_and_changes_nothing(monkeypatch):
    queue = a_queue()
    a_balance(queue, name="hooks", app="shop", amount=1)
    a_balance(queue, amount=3)
    put(queue, dict(number=1), dict(number=2, spent={"labels": 2}))

    def refused(session):
        raise OperationalError("COMMIT", {}, Exception("gone"))

    seen = []

    def claim_paced():
        with queue.claiming("shop", NOW_S) as claiming:
            claiming.candidates(4)
            claiming.cancel((an_id(2),))
            seen.append(claiming.paced(("hooks", "hooks")))
            claiming.take((an_id(1),), NOW_S)

    monkeypatch.setattr(Session, "commit", refused)
    with pytest.raises(Unavailable):
        claim_paced()
    monkeypatch.undo()
    assert seen == [(0, None)]
    assert amounts(queue) == {("shop", "hooks"): 1, ("billing", "labels"): 3}
    assert [(row(queue, n).status, row(queue, n).attempts, row(queue, n).refunded) for n in (1, 2)] == [(PENDING, 0, False)] * 2


@pytest.mark.parametrize(
    "status, due_at, final",
    [
        pytest.param(DELIVERED, None, True, id="delivered"),
        pytest.param(FAILED, None, True, id="failed"),
        pytest.param(PENDING, NOW_S + 70, False, id="pending for a retry"),
    ],
)
def test_finish_writes_the_result_of_the_attempt_it_was_claimed_with(status, due_at, final):
    queue = a_queue()
    put(queue, dict(number=1, status=DELIVERING, attempts=2, lease_until=NOW_S + 60))
    assert queue.finish(an_id(1), 2, status, 500, due_at, NOW_S + 10) == a_record(1, status, 2, 500)
    done = row(queue, 1)
    assert (done.lease_until, done.due_at, done.finished_at) == (None, due_at, NOW_S + 10 if final else None)


def failing_commits(monkeypatch, times):
    """Makes the next `times` commits fail as a database that does not answer; the pauses between tries are kept."""
    real, failed, paused = Session.commit, [], []

    def commit(session):
        if len(failed) < times:
            failed.append(1)
            raise OperationalError("COMMIT", {}, Exception("gone"))
        real(session)

    monkeypatch.setattr(Session, "commit", commit)
    monkeypatch.setattr(db_queue, "sleep", paused.append)
    return paused


def test_finish_is_tried_again_when_the_database_does_not_answer(monkeypatch):
    queue = a_queue()
    put(queue, dict(number=1, status=DELIVERING, attempts=2, lease_until=NOW_S + 60))
    paused = failing_commits(monkeypatch, 2)
    assert queue.finish(an_id(1), 2, DELIVERED, 204, None, NOW_S + 10) == a_record(1, DELIVERED, 2, 204)
    assert (row(queue, 1).status, paused) == (DELIVERED, [0.5, 1.5])


def test_finish_gives_up_after_three_tries(monkeypatch):
    queue = a_queue()
    put(queue, dict(number=1, status=DELIVERING, attempts=2, lease_until=NOW_S + 60))
    paused = failing_commits(monkeypatch, 3)
    with pytest.raises(Unavailable):
        queue.finish(an_id(1), 2, DELIVERED, 204, None, NOW_S + 10)
    monkeypatch.undo()
    assert (row(queue, 1).status, paused) == (DELIVERING, [0.5, 1.5])


def test_an_exhausted_pool_is_unavailable():
    engine = create_engine("sqlite://", poolclass=QueuePool, pool_size=1, max_overflow=0, pool_timeout=0.05)
    queue = DbQueue(engine)
    with engine.connect(), pytest.raises(Unavailable):
        queue.due(NOW_S, 100)


def test_finish_changes_nothing_once_the_attempt_number_moved_on():
    queue = a_queue()
    put(queue, dict(number=1, status=DELIVERING, attempts=3, lease_until=NOW_S + 60), dict(number=2, status=PENDING, attempts=2))
    assert queue.finish(an_id(1), 2, DELIVERED, 204, None, NOW_S) is None
    assert queue.finish(an_id(2), 2, DELIVERED, 204, None, NOW_S) is None
    assert queue.finish(an_id(9), 1, DELIVERED, 204, None, NOW_S) is None
    assert (row(queue, 1).status, row(queue, 1).lease_until, row(queue, 2).status) == (DELIVERING, NOW_S + 60, PENDING)


def test_due_lists_oldest_first_and_skips_disabled_receivers():
    queue = a_queue()
    an_app(queue, "shop")
    an_app(queue, "off", disabled=True)
    an_app(queue, "full")
    an_app(queue, "gone-lease", disabled=True)
    put(
        queue,
        dict(number=1, receiver="shop", accepted_at=NOW_S - 5),
        dict(number=2, receiver="crm", accepted_at=NOW_S - 7),
        dict(number=3, receiver="crm", accepted_at=NOW_S - 1),
        dict(number=4, receiver="off", accepted_at=NOW_S - 9),
        dict(number=5, receiver="later", accepted_at=NOW_S - 9, due_at=NOW_S + 1),
        dict(number=6, receiver="old", accepted_at=NOW_S - 9, expires_at=NOW_S),
        *many(4, start=10, receiver="full", status=DELIVERING, attempts=1, lease_until=NOW_S + 1, accepted_at=NOW_S - 20),
        dict(number=20, receiver="full", accepted_at=NOW_S - 20),
        dict(number=21, receiver="gone-lease", status=DELIVERING, attempts=1, lease_until=NOW_S, accepted_at=NOW_S - 6),
        dict(number=22, receiver="done", status=DELIVERED, accepted_at=NOW_S - 30),
    )
    assert queue.due(NOW_S, 100) == ("crm", "gone-lease", "shop")
    assert queue.due(NOW_S, 2) == ("crm", "gone-lease")


def test_due_lists_the_receivers_with_fewer_attempts_in_flight_first():
    """`shop` has the oldest backlog but 3 attempts in flight, `crm` 1, `desk` none: a freed thread goes to the one
    with the fewest, so a few hung receivers cannot hold every thread."""
    queue = a_queue()
    put(
        queue,
        *many(3, start=10, receiver="shop", status=DELIVERING, attempts=1, lease_until=NOW_S + 30, accepted_at=NOW_S - 50),
        dict(number=20, receiver="shop", accepted_at=NOW_S - 40),
        dict(number=21, receiver="crm", status=DELIVERING, attempts=1, lease_until=NOW_S + 30, accepted_at=NOW_S - 30),
        dict(number=22, receiver="crm", accepted_at=NOW_S - 30),
        dict(number=23, receiver="desk", accepted_at=NOW_S - 5),
        dict(number=24, receiver="lapsed", status=DELIVERING, attempts=1, lease_until=NOW_S, accepted_at=NOW_S - 1),
    )
    assert queue.due(NOW_S, 100) == ("desk", "lapsed", "crm", "shop")


def test_a_receiver_at_its_cap_is_listed_once_a_lease_runs_out():
    queue = a_queue()
    put(
        queue,
        *many(3, start=10, receiver="full", status=DELIVERING, attempts=1, lease_until=NOW_S + 1),
        dict(number=13, receiver="full", status=DELIVERING, attempts=1, lease_until=NOW_S),
        dict(number=20, receiver="full", accepted_at=NOW_S - 20),
    )
    assert queue.due(NOW_S, 100) == ("full",)
    assert queue.due(NOW_S - 1, 100) == ()


def test_expire_makes_waiting_rows_expired_and_never_one_in_flight():
    queue = a_queue()
    put(
        queue,
        dict(number=1, expires_at=NOW_S),
        dict(number=2, expires_at=NOW_S, attempts=2, due_at=NOW_S + 300),
        dict(number=3, expires_at=NOW_S + 1),
        dict(number=4, expires_at=NOW_S, status=DELIVERING, attempts=1, lease_until=NOW_S + 60),
    )
    assert queue.expire(NOW_S) == (a_record(1, EXPIRED), a_record(2, EXPIRED, 2))
    assert queue.expire(NOW_S) == ()
    assert (row(queue, 2).finished_at, row(queue, 2).due_at) == (NOW_S, None)
    assert (row(queue, 3).status, row(queue, 4).status) == (PENDING, DELIVERING)


def test_routes_and_cancel_route():
    queue = a_queue()
    put(
        queue,
        dict(number=1),
        dict(number=2),
        dict(number=3, sender="crm"),
        dict(number=4, status=DELIVERING, attempts=1, lease_until=NOW_S + 60),
        dict(number=5, sender="old", status=FAILED),
    )
    assert queue.routes() == ((JOB, "billing", "shop", "refund"), (JOB, "crm", "shop", "refund"))
    assert queue.cancel_route(JOB, "billing", "shop", "refund", NOW_S + 1) == (a_record(1, CANCELLED), a_record(2, CANCELLED))
    assert queue.cancel_route(JOB, "billing", "shop", "refund", NOW_S + 2) == ()
    assert (row(queue, 1).finished_at, row(queue, 3).status, row(queue, 4).status) == (NOW_S + 1, PENDING, DELIVERING)
    assert queue.routes() == ((JOB, "crm", "shop", "refund"),)


def test_expire_and_cancel_route_change_a_bounded_step_of_rows_at_a_time_lowest_id_first(monkeypatch):
    monkeypatch.setattr(db_queue, "SWEEP_STEP", 2)
    queue = a_queue()
    put(queue, *many(5, expires_at=NOW_S), *many(3, start=10, sender="crm"))
    assert [len(queue.expire(NOW_S)) for _ in range(4)] == [2, 2, 1, 0]
    first = queue.cancel_route(JOB, "crm", "shop", "refund", NOW_S)
    assert [one.id for one in first] == [an_id(10), an_id(11)]
    assert [len(queue.cancel_route(JOB, "crm", "shop", "refund", NOW_S)) for _ in range(2)] == [1, 0]
    assert {row(queue, n).status for n in range(1, 6)} == {EXPIRED}


def test_forget_removes_a_payload_a_final_delivery_still_has_records_after_30_days_and_keys_after_one():
    """A final row with a payload is one an older version made final: every change to a final status removes it."""
    queue = a_queue()
    put(
        queue,
        dict(number=1, status=DELIVERED, finished_at=NOW_S - 3 * DAY),
        dict(number=2, status=FAILED, finished_at=NOW_S - 3 * DAY + 1),
        dict(number=3, status=EXPIRED, finished_at=NOW_S - 30 * DAY),
        dict(number=4, status=CANCELLED, finished_at=NOW_S - 30 * DAY + 1),
        dict(number=5, accepted_at=NOW_S - 40 * DAY, expires_at=NOW_S + 10, key="old"),
        dict(number=6, accepted_at=NOW_S - DAY, key="a-day"),
        dict(number=7, accepted_at=NOW_S - DAY + 1, key="fresh"),
    )
    with Session(queue._engine) as session:
        session.add(CreditKeyRow(app="billing", key="old", answer={}, at=NOW_S - DAY - 1))
        session.add(CreditKeyRow(app="billing", key="fresh", answer={}, at=NOW_S - 10))
        session.commit()
    for _ in range(2):
        queue.forget(NOW_S)
    assert (row(queue, 1).payload, row(queue, 2).payload, row(queue, 4).payload) == (None, None, None)
    assert (row(queue, 3), row(queue, 5).payload) == (None, PAYLOAD)
    assert (row(queue, 5).key, row(queue, 6).key, row(queue, 7).key) == (None, None, "fresh")
    with Session(queue._engine) as session:
        assert session.exec(select(CreditKeyRow.key)).all() == ["fresh"]


@pytest.mark.parametrize("taken", [True, False])
def test_the_sweep_holds_a_lock_no_app_can_be_named(monkeypatch, taken):
    """An app's own lock is its name, which holds no colon."""
    queue, asked = a_queue(), []

    @contextmanager
    def holding(engine, key):
        asked.append(key)
        yield taken

    monkeypatch.setattr(db_queue, "holding", holding)
    with queue.sweeping() as mine:
        assert mine is taken
    assert asked == ["relay:sweep"]


def test_a_database_that_cannot_be_reached_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setattr(db_queue, "sleep", lambda seconds: None)
    queue = DbQueue(open_engine(f"sqlite:///{tmp_path}/missing/queue.db"))
    with pytest.raises(Unavailable):
        queue.due(NOW_S, 100)
    with pytest.raises(Unavailable):
        queue.accept((a_job(1),), "k", {}, NOW_S)
    with pytest.raises(Unavailable), queue.claiming("shop", NOW_S) as claiming:
        claiming.in_flight()
    with pytest.raises(Unavailable):
        queue.finish(an_id(1), 1, DELIVERED, 204, None, NOW_S)


def a_copy(number, receiver, publisher="shop", event="order-shipped", expires_at=NOW_S + 3600):
    """A copy of `publisher`'s event for `receiver`."""
    return Waiting(an_id(number), EVENT, publisher, receiver, event, PAYLOAD, expires_at)


def publication(queue, id):
    with Session(queue._engine) as session:
        return session.get(PublicationRow, id)


def copies_of(queue, id):
    with Session(queue._engine) as session:
        return session.exec(select(DeliveryRow).where(DeliveryRow.publication_id == id).order_by(DeliveryRow.receiver)).all()


def test_publish_writes_the_publication_and_its_copies():
    queue = a_queue()
    published = queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "crm"), a_copy(2, "billing")), "k", {}, NOW_S)
    assert published == Publication("p1", 2, (), {})
    kept = publication(queue, "p1")
    assert (kept.publisher, kept.event, kept.key, kept.copies, kept.skipped, kept.accepted_at, kept.refunded) == (
        "shop",
        "order-shipped",
        "k",
        2,
        [],
        NOW_S,
        False,
    )
    written = copies_of(queue, "p1")
    assert [(row.id, row.kind, row.sender, row.receiver, row.name, row.status, row.key) for row in written] == [
        (an_id(2), EVENT, "shop", "billing", "order-shipped", PENDING, None),
        (an_id(1), EVENT, "shop", "crm", "order-shipped", PENDING, None),
    ]
    assert {(row.payload, row.accepted_at, row.due_at, row.expires_at, row.attempts) for row in written} == {
        (PAYLOAD, NOW_S, NOW_S, NOW_S + 3600, 0)
    }
    assert queue.page("shop", None, "p1", None) == tuple(
        Record(an_id(n), EVENT, "shop", receiver, "order-shipped", PENDING, 0, None, "p1") for n, receiver in ((1, "crm"), (2, "billing"))
    )


def test_a_publish_with_no_copy_is_still_a_publication():
    queue = a_queue()
    assert queue.publish(PublicationId("p1"), "shop", "order-shipped", (), "k", {}, NOW_S) == Publication("p1", 0, (), {})
    assert (publication(queue, "p1").copies, copies_of(queue, "p1")) == (0, [])
    assert queue.published("shop", "k", NOW_S) == Publication("p1", 0, (), {})


def test_a_second_publish_with_the_key_returns_the_first():
    queue = a_queue()
    first = queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "crm"),), "k", {}, NOW_S)
    again = queue.publish(PublicationId("p2"), "shop", "order-shipped", (a_copy(2, "crm"), a_copy(3, "billing")), "k", {}, NOW_S + DAY - 1)
    assert again == first == queue.published("shop", "k", NOW_S + DAY - 1) == Publication("p1", 1, (), {})
    assert (publication(queue, "p2"), row(queue, 2), row(queue, 3)) == (None, None, None)
    assert queue.published("crm", "k", NOW_S) is None


def test_a_publish_key_a_day_old_is_new():
    queue = a_queue()
    queue.publish(PublicationId("p1"), "shop", "order-shipped", (), "k", {}, NOW_S)
    assert queue.published("shop", "k", NOW_S + DAY) is None
    assert queue.publish(PublicationId("p2"), "shop", "order-shipped", (), "k", {}, NOW_S + DAY) == Publication("p2", 0, (), {})
    assert (publication(queue, "p1").key, publication(queue, "p2").key) == (None, "k")


def test_a_publish_key_and_a_job_key_never_meet():
    queue = a_queue()
    sent = queue.accept((a_job(1, sender="shop", receiver="crm"),), "k", {}, NOW_S)
    published = queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(2, "crm"),), "k", {}, NOW_S)
    assert (sent, published) == (Accepted({"crm": an_id(1)}, {}), Publication("p1", 1, (), {}))
    assert queue.answered("shop", "k", NOW_S) == sent


def test_a_key_two_requests_publish_under_at_once_makes_one_publication(monkeypatch):
    """The other request wrote its publication after this one looked the key up: the unique index refuses this one,
    which is rolled back, and the other's answer is returned."""
    queue = a_queue()
    first = queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "crm"),), "k", {}, NOW_S)
    looked_up = []
    published = queue._published

    def missed_once(session, publisher, key, now):
        looked_up.append(key)
        return None if len(looked_up) == 1 else published(session, publisher, key, now)

    monkeypatch.setattr(queue, "_published", missed_once)
    assert queue.publish(PublicationId("p2"), "shop", "order-shipped", (a_copy(2, "crm"),), "k", {}, NOW_S + 1) == first
    assert (publication(queue, "p2"), row(queue, 2), len(looked_up)) == (None, None, 2)


def test_a_publish_locks_its_key_then_its_subscribers_in_name_order(monkeypatch):
    queue, taken = a_queue(), []
    monkeypatch.setattr(db_queue, "xact_lock", lambda session, key: taken.append(key))
    queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "crm"), a_copy(2, "billing")), "k", {}, NOW_S)
    assert taken == ["publish:shop:k", "queue:billing", "queue:crm"]


def test_a_publish_leaves_out_only_the_subscribers_whose_queue_is_full():
    queue = a_queue()
    put(
        queue,
        *many(1000, sender="shop", receiver="crm"),
        *many(999, start=2000, sender="shop", receiver="billing"),
        *many(10, start=3000, sender="shop", receiver="billing", status=DELIVERED),
        *many(5, start=3100, sender="shop", receiver="billing", status=FAILED),
        *many(10_000, start=10_000, sender="desk", receiver="ops"),
        *many(9_999, start=30_000, sender="desk", receiver="hr"),
        *many(3, start=50_000, sender="shop", receiver="hr", status=CANCELLED),
    )
    copies = tuple(a_copy(100_000 + n, receiver) for n, receiver in enumerate(("crm", "billing", "ops", "hr")))
    published = queue.publish(PublicationId("p1"), "shop", "order-shipped", copies, "k", {"events": 1}, NOW_S)
    assert published == Publication("p1", 2, ("crm", "ops"), {})
    assert [row.receiver for row in copies_of(queue, "p1")] == ["billing", "hr"]
    assert (publication(queue, "p1").copies, publication(queue, "p1").skipped) == (2, ["crm", "ops"])


def test_rows_in_flight_do_not_count_toward_a_cap():
    queue = a_queue()
    put(queue, *many(999, sender="shop", receiver="crm"), *many(5, start=2000, sender="shop", receiver="crm", status=DELIVERING))
    assert queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(9000, "crm"),), None, {}, NOW_S) == Publication(
        "p1", 1, (), {}
    )


def test_a_publish_whose_every_subscriber_is_full_is_kept_with_its_skips():
    queue = a_queue()
    put(queue, *many(1000, sender="shop", receiver="crm"))
    published = queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(9000, "crm"),), "k", {}, NOW_S)
    assert published == Publication("p1", 0, ("crm",), {})
    assert (row(queue, 9000), copies_of(queue, "p1")) == (None, [])
    assert queue.published("shop", "k", NOW_S + 1) == published


def test_forget_removes_a_publication_once_its_copies_are_gone_and_it_is_30_days_old():
    queue = a_queue()
    for id, at in (("old", NOW_S - 30 * DAY), ("kept", NOW_S - 30 * DAY), ("young", NOW_S - 30 * DAY + 1), ("done", NOW_S - 40 * DAY)):
        queue.publish(PublicationId(id), "shop", "order-shipped", (), None, {}, at)
    put(
        queue,
        dict(number=1, kind=EVENT, publication_id="kept", status=DELIVERED, finished_at=NOW_S - 30 * DAY + 1, accepted_at=NOW_S - 30 * DAY),
        dict(number=2, kind=EVENT, publication_id="done", status=FAILED, finished_at=NOW_S - 30 * DAY, accepted_at=NOW_S - 40 * DAY),
    )
    for _ in range(2):
        queue.forget(NOW_S)
    with Session(queue._engine) as session:
        assert sorted(session.exec(select(PublicationRow.id)).all()) == ["kept", "young"]
    assert (row(queue, 1).status, row(queue, 2)) == (DELIVERED, None)


def test_a_publish_to_a_database_that_cannot_be_reached_is_unavailable(tmp_path):
    queue = DbQueue(open_engine(f"sqlite:///{tmp_path}/missing/queue.db"))
    with pytest.raises(Unavailable):
        queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "crm"),), "k", {}, NOW_S)
    with pytest.raises(Unavailable):
        queue.published("shop", "k", NOW_S)


def a_balance(queue, name="labels", amount=5, capacity=10, app="billing", refill=Refill()):
    with Session(queue._engine) as session:
        session.add(
            BalanceRow(
                app=app,
                name=name,
                amount=amount,
                capacity=capacity,
                mode=refill.mode,
                refill_amount=refill.amount,
                refill_per=refill.per,
                at=NOW_S * MICRO,
            )
        )
        session.commit()


def amounts(queue):
    """Each balance's amount, by `(app, name)`."""
    with Session(queue._engine) as session:
        return {(held.app, held.name): held.amount for held in session.exec(select(BalanceRow))}


def drop_balance(queue, name, app="billing"):
    with Session(queue._engine) as session:
        session.delete(session.get(BalanceRow, (app, name)))
        session.commit()


def test_accept_takes_the_spend_once_a_job_from_the_sender_s_own_balances():
    queue = a_queue()
    a_balance(queue)
    a_balance(queue, app="shop")
    accepted = queue.accept((a_job(1), a_job(2, receiver="crm")), None, {"labels": 2, "gone": 1}, NOW_S)
    assert accepted == Accepted({"shop": an_id(1), "crm": an_id(2)}, {"labels": 4})
    assert amounts(queue) == {("billing", "labels"): 1, ("shop", "labels"): 5}
    assert (row(queue, 1).spent, row(queue, 2).spent, row(queue, 1).refunded) == ({"labels": 2}, {"labels": 2}, False)


def test_a_send_spending_from_no_balance_that_exists_is_queued_and_charged_nothing():
    queue = a_queue()
    assert queue.accept((a_job(1),), None, {"labels": 1}, NOW_S) == Accepted({"shop": an_id(1)}, {})
    assert row(queue, 1).status == PENDING


@pytest.mark.parametrize(
    "balances, spend, retry_after",
    [
        pytest.param([dict(amount=0, refill=Refill(STEADY, 1, 30))], {"labels": 1}, 60, id="short, two jobs refilling in 60 seconds"),
        pytest.param([dict(amount=0)], {"labels": 1}, None, id="short, never refilling"),
        pytest.param(
            [dict(), dict(name="stamps", amount=1, refill=Refill(STEADY, 1, 30))], {"labels": 1, "stamps": 2}, 90, id="one of two"
        ),
        pytest.param([dict(capacity=5, refill=Refill(STEADY, 1, 30))], {"labels": 6}, None, id="more than the capacity"),
        pytest.param([dict(capacity=5, refill=Refill(STEADY, 1, 30))], {"labels": 3}, None, id="two jobs, more than the capacity in all"),
    ],
)
def test_a_short_send_writes_nothing_and_takes_nothing(balances, spend, retry_after):
    queue = a_queue()
    for held in balances:
        a_balance(queue, **held)
    before = amounts(queue)
    with pytest.raises(CreditsShort) as refused:
        queue.accept((a_job(1), a_job(2, receiver="crm")), "k", spend, NOW_S)
    assert (refused.value.retry_after, amounts(queue), row(queue, 1), queue.answered("billing", "k", NOW_S)) == (
        retry_after,
        before,
        None,
        None,
    )


def test_the_same_send_key_again_charges_nothing_more():
    queue = a_queue()
    a_balance(queue)
    first = queue.accept((a_job(1),), "k", {"labels": 2}, NOW_S)
    again = queue.accept((a_job(2),), "k", {"labels": 2}, NOW_S + 1)
    assert again == first == Accepted({"shop": an_id(1)}, {"labels": 2})
    assert (amounts(queue), row(queue, 2)) == ({("billing", "labels"): 3}, None)


@pytest.mark.parametrize(
    "fails, real",
    [
        pytest.param("take", db_queue.take, id="a failure after the take, before the rows are written"),
        pytest.param("written", db_queue.written, id="a failure after the rows are written"),
    ],
)
def test_the_charge_and_the_job_are_one_transaction(monkeypatch, fails, real):
    """The step named goes through, then fails: neither the charge nor the job is left."""
    queue = a_queue()
    a_balance(queue)

    def then_fail(*args, **kwargs):
        real(*args, **kwargs)
        raise RuntimeError

    monkeypatch.setattr(db_queue, fails, then_fail)
    with pytest.raises(RuntimeError):
        queue.accept((a_job(1),), "k", {"labels": 2}, NOW_S)
    with pytest.raises(RuntimeError):
        queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(2, "crm", publisher="billing"),), "k", {"labels": 2}, NOW_S)
    assert (amounts(queue), row(queue, 1), row(queue, 2), publication(queue, "p1")) == ({("billing", "labels"): 5}, None, None, None)


def test_a_failed_refund_leaves_the_status_as_it_was(monkeypatch):
    queue = a_queue()
    a_balance(queue)
    queue.accept((a_job(1),), None, {"labels": 2}, NOW_S)

    def fail(*args, **kwargs):
        raise RuntimeError

    monkeypatch.setattr(db_queue, "give", fail)
    with pytest.raises(RuntimeError):
        queue.cancel("billing", (an_id(1),), NOW_S)
    assert (row(queue, 1).status, row(queue, 1).refunded, amounts(queue)) == (PENDING, False, {("billing", "labels"): 3})


def cancelled_by_sender(queue):
    return queue.cancel("billing", (an_id(1),), NOW_S + 1)


def cancelled_in_a_claim(queue):
    """As the dispatcher does: the candidates are read, and locked, before those that lost their consent are cancelled."""
    with queue.claiming("shop", NOW_S + 1) as claiming:
        claiming.candidates(4)
        return claiming.cancel((an_id(1),))


def failed_by_put_back(queue):
    with queue.claiming("shop", NOW_S + 1) as claiming:
        return claiming.put_back()


def failed_by_finish(queue):
    found = queue.finish(an_id(1), 6, FAILED, 500, None, NOW_S + 1)
    return () if found is None else (found,)


def expired(queue):
    return queue.expire(NOW_S + 3600)


def cancelled_by_route(queue):
    return queue.cancel_route(JOB, "billing", "shop", "refund", NOW_S + 1)


IN_FLIGHT = dict(status=DELIVERING, attempts=6, lease_until=NOW_S, due_at=None)


@pytest.mark.parametrize(
    "stands, change, status",
    [
        pytest.param({}, cancelled_by_sender, CANCELLED, id="the sender cancels"),
        pytest.param({}, cancelled_in_a_claim, CANCELLED, id="a claim cancels what lost its consent"),
        pytest.param(IN_FLIGHT, failed_by_put_back, FAILED, id="a lapsed lease on the last attempt fails"),
        pytest.param(IN_FLIGHT | dict(lease_until=NOW_S + 60), failed_by_finish, FAILED, id="the last attempt fails"),
        pytest.param({}, expired, EXPIRED, id="the sweep expires it"),
        pytest.param({}, cancelled_by_route, CANCELLED, id="the sweep cancels a route that lost its consent"),
    ],
)
def test_a_failed_an_expired_and_a_cancelled_job_each_give_the_credits_back_once(stands, change, status):
    queue = a_queue()
    a_balance(queue, amount=3)
    put(queue, dict(number=1, spent={"labels": 2}, **stands))
    assert [record.status for record in change(queue)] == [status]
    assert change(queue) in ((), None)
    assert (row(queue, 1).status, row(queue, 1).refunded, amounts(queue)) == (status, True, {("billing", "labels"): 5})


def delivered_by_finish(queue):
    return (queue.finish(an_id(1), 6, DELIVERED, 204, None, NOW_S + 1),)


@pytest.mark.parametrize(
    "stands, change, status",
    [
        pytest.param(IN_FLIGHT | dict(lease_until=NOW_S + 60), delivered_by_finish, DELIVERED, id="an attempt delivers it"),
        pytest.param(IN_FLIGHT | dict(lease_until=NOW_S + 60), failed_by_finish, FAILED, id="the last attempt fails"),
        pytest.param(IN_FLIGHT, failed_by_put_back, FAILED, id="a lapsed lease on the last attempt fails"),
        pytest.param({}, expired, EXPIRED, id="the sweep expires it"),
        pytest.param({}, cancelled_by_sender, CANCELLED, id="the sender cancels"),
        pytest.param({}, cancelled_in_a_claim, CANCELLED, id="a claim cancels what lost its consent"),
        pytest.param({}, cancelled_by_route, CANCELLED, id="the sweep cancels a route that lost its consent"),
    ],
)
def test_the_change_that_makes_a_delivery_final_removes_its_payload(stands, change, status):
    queue = a_queue()
    put(queue, dict(number=1, **stands), dict(number=2, sender="crm", receiver="crm", expires_at=NOW_S + 7200))
    assert [record.status for record in change(queue)] == [status]
    assert (row(queue, 1).status, row(queue, 1).payload, row(queue, 2).payload) == (status, None, PAYLOAD)


def retried_by_finish(queue):
    queue.finish(an_id(1), 2, PENDING, 500, NOW_S + 1, NOW_S + 1)


@pytest.mark.parametrize(
    "stands, change",
    [
        pytest.param(dict(lease_until=NOW_S + 60), retried_by_finish, id="an attempt that is to be made again"),
        pytest.param({}, failed_by_put_back, id="a lapsed lease before the last attempt"),
    ],
)
def test_a_delivery_put_back_to_be_tried_again_keeps_its_payload_for_the_next_attempt(stands, change):
    queue = a_queue()
    put(queue, dict(number=1, **IN_FLIGHT | dict(attempts=2) | stands))
    change(queue)
    assert (row(queue, 1).status, row(queue, 1).payload) == (PENDING, PAYLOAD)
    with queue.claiming("shop", NOW_S + 1) as claiming:
        assert [job.payload for job in claiming.candidates(4)] == [PAYLOAD]
        assert claiming.take((an_id(1),), NOW_S + 1) == {an_id(1): 3}
    assert (row(queue, 1).status, row(queue, 1).payload) == (DELIVERING, PAYLOAD)


def test_a_key_seen_again_after_its_job_is_final_returns_the_first_answer_and_stores_no_payload():
    queue = a_queue()
    first = queue.accept((a_job(1, payload=PAYLOAD),), "k", {}, NOW_S)
    assert queue.cancel("billing", (an_id(1),), NOW_S + 1) == (a_record(1, CANCELLED),)
    assert queue.answered("billing", "k", NOW_S + 2) == first
    assert queue.accept((a_job(2, payload=PAYLOAD),), "k", {}, NOW_S + 2) == first
    assert (row(queue, 1).payload, row(queue, 2)) == (None, None)


def test_a_late_finish_on_a_final_row_gives_nothing_back():
    queue = a_queue()
    a_balance(queue, amount=3)
    put(queue, dict(number=1, spent={"labels": 2}, **IN_FLIGHT))
    failed_by_put_back(queue)
    assert queue.finish(an_id(1), 6, FAILED, 500, None, NOW_S + 2) is None
    assert amounts(queue) == {("billing", "labels"): 5}


def test_a_delivered_job_is_not_refunded():
    queue = a_queue()
    a_balance(queue, amount=3)
    put(queue, dict(number=1, spent={"labels": 2}, **IN_FLIGHT | dict(lease_until=NOW_S + 60)))
    assert queue.finish(an_id(1), 6, DELIVERED, 204, None, NOW_S + 1).status == DELIVERED
    assert (row(queue, 1).refunded, amounts(queue)) == (False, {("billing", "labels"): 3})


def test_a_job_put_back_for_a_retry_is_not_refunded():
    queue = a_queue()
    a_balance(queue, amount=3)
    put(queue, dict(number=1, spent={"labels": 2}, **IN_FLIGHT | dict(attempts=2)))
    assert failed_by_put_back(queue) == ()
    assert queue.finish(an_id(1), 2, PENDING, 500, NOW_S + 70, NOW_S + 1) is None
    assert (row(queue, 1).status, amounts(queue)) == (PENDING, {("billing", "labels"): 3})


def test_a_refund_never_passes_capacity():
    queue = a_queue()
    a_balance(queue, amount=9)
    put(queue, dict(number=1, spent={"labels": 2}))
    cancelled_by_sender(queue)
    assert amounts(queue) == {("billing", "labels"): 10}


def test_a_refund_to_a_deleted_balance_is_dropped():
    queue = a_queue()
    a_balance(queue, amount=3)
    a_balance(queue, name="stamps", amount=3)
    queue.accept((a_job(1),), None, {"labels": 2, "stamps": 2}, NOW_S)
    drop_balance(queue, "labels")
    assert [record.status for record in cancelled_by_sender(queue)] == [CANCELLED]
    assert (row(queue, 1).refunded, amounts(queue)) == (True, {("billing", "stamps"): 3})


def test_a_late_refund_lands_in_a_balance_deleted_and_made_again_under_the_name_never_above_its_capacity():
    queue = a_queue()
    a_balance(queue, amount=5)
    queue.accept((a_job(1),), None, {"labels": 4}, NOW_S)
    drop_balance(queue, "labels")
    a_balance(queue, amount=1, capacity=3)
    assert [record.status for record in cancelled_by_sender(queue)] == [CANCELLED]
    assert (row(queue, 1).refunded, amounts(queue)) == (True, {("billing", "labels"): 3})


def test_refunds_give_back_to_each_sender_in_name_order_once_a_claim_ends(monkeypatch):
    """A claim gives back once, as it ends, whatever made its rows final, so its balances are locked once and in
    order."""
    queue, given = a_queue(), []
    put(
        queue,
        dict(number=1, sender="crm", spent={"b": 1}, **IN_FLIGHT),
        dict(number=2, sender="billing", spent={"b": 1, "a": 1}),
        dict(number=3, sender="billing", spent={"c": 2}, **IN_FLIGHT),
        dict(number=4, sender="crm", kind=EVENT, spent={"a": 1}),
    )
    monkeypatch.setattr(db_queue, "give", lambda session, app, owed, now, skip_missing: given.append((app, owed, now, skip_missing)))
    with queue.claiming("shop", NOW_S + 1) as claiming:
        claiming.put_back()
        claiming.cancel((an_id(2), an_id(4)))
        assert given == []
    assert given == [("billing", {"a": 1, "b": 1, "c": 2}, (NOW_S + 1) * MICRO, True), ("crm", {"b": 1}, (NOW_S + 1) * MICRO, True)]


def test_balances_are_locked_in_name_order():
    queue, statements = a_queue(), []
    a_balance(queue, name="b")
    a_balance(queue, name="a")
    event.listen(queue._engine, "before_cursor_execute", lambda conn, cursor, statement, *rest: statements.append(statement))
    queue.accept((a_job(1),), None, {"b": 1, "a": 1}, NOW_S)
    read = [statement for statement in statements if "FROM balances" in statement]
    assert len(read) == 1 and read[0].rstrip().endswith("ORDER BY balances.name")
    assert amounts(queue) == {("billing", "a"): 4, ("billing", "b"): 4}


def test_publish_charges_once_whatever_the_copies():
    queue = a_queue()
    a_balance(queue, app="shop")
    published = queue.publish(
        PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "crm"), a_copy(2, "billing")), "k", {"labels": 2}, NOW_S
    )
    assert published == Publication("p1", 2, (), {"labels": 2})
    assert (amounts(queue), publication(queue, "p1").spent, [copy.spent for copy in copies_of(queue, "p1")]) == (
        {("shop", "labels"): 3},
        {"labels": 2},
        [None, None],
    )
    again = queue.publish(PublicationId("p2"), "shop", "order-shipped", (a_copy(3, "crm"),), "k", {"labels": 2}, NOW_S + 1)
    assert (again, amounts(queue)) == (published, {("shop", "labels"): 3})


def test_a_publish_making_no_copy_charges_nothing_and_a_short_balance_does_not_refuse_it():
    queue = a_queue()
    a_balance(queue, app="shop", amount=0)
    put(queue, *many(1000, sender="shop", receiver="crm"))
    assert queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(9000, "crm"),), None, {"labels": 1}, NOW_S) == (
        Publication("p1", 0, ("crm",), {})
    )
    assert queue.publish(PublicationId("p2"), "shop", "order-shipped", (), None, {"labels": 1}, NOW_S) == Publication("p2", 0, (), {})
    with pytest.raises(CreditsShort):
        queue.publish(PublicationId("p3"), "shop", "order-shipped", (a_copy(9001, "billing"),), None, {"labels": 1}, NOW_S)
    assert (publication(queue, "p3"), row(queue, 9001), amounts(queue)) == (None, None, {("shop", "labels"): 0})


def paid_publication(queue, spent={"labels": 2}):
    """`p1`, by `shop`, with copies 1 for `billing` and 2 for `crm`, having spent `spent`."""
    a_balance(queue, app="shop", amount=3)
    queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "billing"), a_copy(2, "crm")), None, spent, NOW_S)


def test_an_event_copy_is_never_refunded_on_its_own():
    queue = a_queue()
    paid_publication(queue)
    assert [record.status for record in queue.cancel("shop", (an_id(1),), NOW_S + 1)] == [CANCELLED]
    assert (row(queue, 1).refunded, amounts(queue)) == (False, {("shop", "labels"): 1})


def deliver(queue, number, status):
    with queue.claiming(row(queue, number).receiver, NOW_S + 1) as claiming:
        claiming.take((an_id(number),), NOW_S + 1)
    queue.finish(an_id(number), 1, status, None, None, NOW_S + 2)


@pytest.mark.parametrize(
    "first, second, given",
    [
        pytest.param(FAILED, None, 0, id="failed and pending: nothing"),
        pytest.param(FAILED, DELIVERED, 0, id="failed and delivered: nothing"),
        pytest.param(DELIVERED, CANCELLED, 0, id="delivered and cancelled: nothing"),
        pytest.param(FAILED, EXPIRED, 1, id="failed and expired: once"),
        pytest.param(CANCELLED, CANCELLED, 1, id="both cancelled: once"),
    ],
)
def test_a_publication_is_refunded_only_when_every_copy_is_final_and_none_was_delivered(first, second, given):
    queue = a_queue()
    paid_publication(queue)
    for number, status in ((1, first), (2, second)):
        if status in (FAILED, DELIVERED):
            deliver(queue, number, status)
        elif status == CANCELLED:
            queue.cancel("shop", (an_id(number),), NOW_S + 1)
        elif status == EXPIRED:
            queue.expire(NOW_S + 3600)
    assert [queue.refund_publications(NOW_S + 4000) for _ in range(2)] == [given, 0]
    assert (publication(queue, "p1").refunded, amounts(queue)) == (bool(given), {("shop", "labels"): 1 + 2 * given})


def test_a_publication_that_spent_nothing_gives_nothing_back():
    queue = a_queue()
    paid_publication(queue, spent={})
    queue.cancel("shop", (an_id(1), an_id(2)), NOW_S + 1)
    assert (queue.refund_publications(NOW_S + 2), amounts(queue)) == (0, {("shop", "labels"): 3})


def test_forget_keeps_every_copy_of_a_publication_until_all_are_final_for_30_days():
    queue = a_queue()
    for id in ("p1", "p2"):
        queue.publish(PublicationId(id), "shop", "order-shipped", (), None, {}, NOW_S - 40 * DAY)
    put(
        queue,
        dict(number=1, kind=EVENT, publication_id="p1", status=DELIVERED, finished_at=NOW_S - 31 * DAY, accepted_at=NOW_S - 40 * DAY),
        dict(number=2, kind=EVENT, publication_id="p1", status=DELIVERING, accepted_at=NOW_S - 40 * DAY),
        dict(number=3, kind=EVENT, publication_id="p2", status=DELIVERED, finished_at=NOW_S - 31 * DAY, accepted_at=NOW_S - 40 * DAY),
        dict(number=4, kind=EVENT, publication_id="p2", status=FAILED, finished_at=NOW_S - 30 * DAY + 1, accepted_at=NOW_S - 40 * DAY),
        dict(number=5, kind=EVENT, publication_id="p2", status=FAILED, finished_at=NOW_S - 30 * DAY + 1, accepted_at=NOW_S - 40 * DAY),
    )
    queue.forget(NOW_S)
    assert [row(queue, n) is not None for n in range(1, 6)] == [True] * 5
    queue.forget(NOW_S + 1)
    assert [row(queue, n) is not None for n in range(1, 6)] == [True, True, False, False, False]
    assert (publication(queue, "p1") is not None, publication(queue, "p2")) == (True, None)


def delivered_publication(queue, delivered_at=NOW_S + 2):
    """`p1`, by `shop`, paid 2, accepted now, whose one copy was delivered at `delivered_at`."""
    a_balance(queue, app="shop", amount=3)
    queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(1, "crm"),), None, {"labels": 2}, NOW_S)
    with Session(queue._engine) as session:
        copy = session.get(DeliveryRow, an_id(1))
        copy.status, copy.finished_at, copy.due_at = DELIVERED, delivered_at, None
        session.commit()


def test_a_publication_whose_copies_were_removed_before_it_is_never_refunded(monkeypatch):
    """`forget` removed the delivered copy, then failed before it removed the publication."""
    queue, steps = a_queue(), []
    delivered_publication(queue)
    real = db_queue.transaction

    @contextmanager
    def failing_at_the_third(engine):
        steps.append(1)
        if len(steps) == 3:
            raise Unavailable()
        with real(engine) as session:
            yield session

    monkeypatch.setattr(db_queue, "transaction", failing_at_the_third)
    with pytest.raises(Unavailable):
        queue.forget(NOW_S + 31 * DAY)
    monkeypatch.setattr(db_queue, "transaction", real)
    assert (row(queue, 1), publication(queue, "p1").refunded) == (None, False)
    assert (queue.refund_publications(NOW_S + 31 * DAY), amounts(queue)) == (0, {("shop", "labels"): 1})


def test_a_copy_finished_before_its_publication_was_accepted_leaves_nothing_to_refund():
    """The dispatcher's clock is 2 seconds behind the API's: one `forget` removes the copy and keeps the publication."""
    queue = a_queue()
    delivered_publication(queue, delivered_at=NOW_S - 2)
    queue.forget(NOW_S - 2 + 30 * DAY)
    assert (row(queue, 1), publication(queue, "p1") is not None) == (None, True)
    assert (queue.refund_publications(NOW_S + 30 * DAY), amounts(queue)) == (0, {("shop", "labels"): 1})


def test_a_publication_that_spent_nothing_is_not_even_looked_at():
    queue = a_queue()
    paid_publication(queue, spent={})
    queue.cancel("shop", (an_id(1), an_id(2)), NOW_S + 1)
    with Session(queue._engine) as session:
        assert session.exec(select(PublicationRow.id).where(PublicationRow.spent.is_(None))).all() == ["p1"]
    statements = []
    event.listen(queue._engine, "before_cursor_execute", lambda conn, cursor, statement, *rest: statements.append(statement))
    queue.refund_publications(NOW_S + 2)
    assert any("publications.spent IS NOT NULL" in statement for statement in statements)


@pytest.mark.parametrize("other", [DELIVERED, PENDING, FAILED], ids=["and another delivered", "and another pending", "and another failed"])
def test_a_paid_publication_with_a_delivered_copy_is_settled_and_never_weighed_again(other):
    """It can never be given back, so it leaves the scan the sweep makes every 30 seconds."""
    queue = a_queue()
    paid_publication(queue)
    deliver(queue, 1, DELIVERED)
    if other != PENDING:
        deliver(queue, 2, other)
    assert queue.refund_publications(NOW_S + 4000) == 0
    assert (publication(queue, "p1").settled, publication(queue, "p1").refunded, amounts(queue)) == (True, False, {("shop", "labels"): 1})
    statements = []
    event.listen(queue._engine, "before_cursor_execute", lambda conn, cursor, statement, *rest: statements.append(statement))
    queue.refund_publications(NOW_S + 4001)
    assert all(
        "publications.settled IS 0" in statement or "publications.settled = 0" in statement or "NOT publications.settled" in statement
        for statement in statements
        if "FROM publications" in statement
    )


def test_a_paid_publication_with_no_copy_delivered_yet_is_not_settled():
    queue = a_queue()
    paid_publication(queue)
    deliver(queue, 1, FAILED)
    assert (queue.refund_publications(NOW_S + 4000), publication(queue, "p1").settled) == (0, False)


@pytest.mark.parametrize(
    "table, name, where",
    [
        pytest.param(PublicationRow, "ix_publications_open", "NOT refunded AND NOT settled AND spent IS NOT NULL", id="the refund scan"),
        pytest.param(PublicationRow, "ix_publications_accepted_at", None, id="forgetting publications"),
        pytest.param(PublicationRow, "ix_publications_keyed_accepted_at", "key IS NOT NULL", id="forgetting publications' keys"),
        pytest.param(DeliveryRow, "ix_deliveries_keyed_accepted_at", "key IS NOT NULL", id="forgetting jobs' keys"),
        pytest.param(DeliveryRow, "ix_deliveries_payload_finished_at", "payload IS NOT NULL", id="forgetting payloads"),
    ],
)
def test_the_sweep_s_scans_have_indexes_of_their_own(table, name, where):
    found = {index.name: index for index in table.__table__.indexes}[name]
    for dialect in ("postgresql", "sqlite"):
        held = found.dialect_options[dialect]["where"]
        assert (None if held is None else str(held)) == where


def kept(queue):
    """The lines kept for a dispatcher, oldest first, each as the delivery or the publication it is about."""
    with Session(queue._engine) as session:
        return [(line.delivery_id, line.publication_id) for line in session.exec(select(LineRow).order_by(LineRow.id))]


def test_a_cancel_keeps_a_line_for_each_delivery_it_stopped_and_for_no_other():
    queue = a_queue()
    put(queue, dict(number=1), dict(number=2, sender="crm"), dict(number=3, status=DELIVERING, attempts=1), dict(number=4))
    queue.cancel("billing", (an_id(4), an_id(3), an_id(2), an_id(1)), NOW_S)
    queue.cancel("billing", (an_id(1),), NOW_S + 1)
    assert kept(queue) == [(an_id(1), None), (an_id(4), None)]


def test_a_cancel_and_its_lines_are_one_transaction(monkeypatch):
    queue = a_queue()
    put(queue, dict(number=1))

    def refused(session):
        raise OperationalError("COMMIT", {}, Exception("gone"))

    monkeypatch.setattr(Session, "commit", refused)
    with pytest.raises(Unavailable):
        queue.cancel("billing", (an_id(1),), NOW_S)
    monkeypatch.undo()
    assert (row(queue, 1).status, kept(queue)) == (PENDING, [])


def test_a_publish_keeps_one_line_when_it_leaves_a_subscriber_out_and_none_when_it_does_not():
    queue = a_queue()
    put(queue, *many(1000, sender="shop", receiver="crm"))
    queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(9000, "crm"), a_copy(9001, "billing")), "k", {}, NOW_S)
    queue.publish(PublicationId("p2"), "shop", "order-shipped", (a_copy(9002, "billing"),), None, {}, NOW_S)
    queue.publish(PublicationId("p3"), "shop", "order-shipped", (a_copy(9003, "crm"),), "k", {}, NOW_S + 1)
    assert kept(queue) == [(None, "p1")]


def test_a_publish_and_its_line_are_one_transaction(monkeypatch):
    queue = a_queue()
    put(queue, *many(1000, sender="shop", receiver="crm"))

    def refused(session):
        raise OperationalError("COMMIT", {}, Exception("gone"))

    monkeypatch.setattr(Session, "commit", refused)
    with pytest.raises(Unavailable):
        queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(9000, "crm"),), None, {}, NOW_S)
    monkeypatch.undo()
    assert (publication(queue, "p1"), kept(queue)) == (None, [])


def test_lines_hands_each_line_out_once_oldest_first_and_keeps_none_it_handed_out():
    queue = a_queue()
    put(queue, *many(3), *many(1000, start=1000, sender="shop", receiver="crm"))
    queue.cancel("billing", (an_id(2), an_id(1)), NOW_S)
    queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(9000, "crm"), a_copy(9001, "ops")), None, {}, NOW_S)
    queue.cancel("billing", (an_id(3),), NOW_S)
    assert queue.lines(2) == Lines((a_record(1, CANCELLED), a_record(2, CANCELLED)), ())
    assert queue.lines(10) == Lines((a_record(3, CANCELLED),), (Skip(PublicationId("p1"), "shop", "order-shipped", ("crm",)),))
    assert (queue.lines(10), kept(queue)) == (Lines((), ()), [])


def test_a_line_whose_delivery_or_publication_is_gone_is_dropped():
    queue = a_queue()
    with Session(queue._engine) as session:
        session.add_all([LineRow(delivery_id=an_id(7)), LineRow(publication_id="gone")])
        session.commit()
    assert (queue.lines(10), kept(queue)) == (Lines((), ()), [])


def test_lines_passes_over_the_rows_another_transaction_holds():
    """Two dispatchers never wait on each other for a line, and never both take it: the first to lock it removes it.
    Only Postgres honours SKIP LOCKED; here the statement is looked at."""
    queue, statements = a_queue(), []

    @event.listens_for(queue._engine, "before_execute")
    def seen(connection, statement, multiparams, params, execution_options):
        statements.append(str(statement.compile(dialect=postgresql.dialect())))

    queue.lines(10)
    assert [text for text in statements if "FROM outcome_lines" in text and "FOR UPDATE SKIP LOCKED" in text]


def test_no_more_lines_are_kept_than_may_be_and_the_oldest_are_dropped_unwritten(monkeypatch):
    """With no dispatcher running nothing takes the lines, so the request that keeps one drops those too old."""
    monkeypatch.setattr(db_queue, "MOST_LINES_KEPT", 3)
    queue = a_queue()
    put(queue, *many(5), *many(1000, start=1000, sender="shop", receiver="crm"))
    for number in (1, 2, 3, 4):
        queue.cancel("billing", (an_id(number),), NOW_S)
    assert kept(queue) == [(an_id(2), None), (an_id(3), None), (an_id(4), None)]
    queue.publish(PublicationId("p1"), "shop", "order-shipped", (a_copy(9000, "crm"),), None, {}, NOW_S)
    queue.cancel("billing", (an_id(5),), NOW_S)
    assert kept(queue) == [(an_id(4), None), (None, "p1"), (an_id(5), None)]


def test_a_line_holds_no_payload_only_what_it_is_about():
    assert sorted(column.name for column in LineRow.__table__.columns) == ["delivery_id", "id", "publication_id"]


def in_flight_row(queue, attempts=2, **fields):
    put(queue, dict(number=1, status=DELIVERING, attempts=attempts, lease_until=NOW_S + 60, spent={"labels": 2}, http_status=500, **fields))


def test_release_puts_an_attempt_that_was_not_made_back_to_wait_uncounted():
    queue = a_queue()
    a_balance(queue, amount=3)
    in_flight_row(queue)
    assert queue.release(an_id(1), 2, NOW_S + 5) == a_record(1, PENDING, 1, 500)
    back = row(queue, 1)
    assert (back.status, back.attempts, back.due_at, back.lease_until, back.finished_at) == (PENDING, 1, NOW_S + 5, None, None)
    assert (back.payload, back.refunded, amounts(queue)) == (PAYLOAD, False, {("billing", "labels"): 3})


def test_release_changes_nothing_once_the_attempt_moved_on():
    queue = a_queue()
    put(
        queue,
        dict(number=1, status=DELIVERING, attempts=3, lease_until=NOW_S + 60),
        dict(number=2, status=PENDING, attempts=2),
        dict(number=3, status=FAILED, attempts=6),
    )
    assert [queue.release(an_id(number), 2, NOW_S) for number in (1, 2, 3, 9)] == [None] * 4
    assert queue.release(an_id(3), 6, NOW_S) is None
    assert [(row(queue, n).status, row(queue, n).attempts) for n in (1, 2, 3)] == [(DELIVERING, 3), (PENDING, 2), (FAILED, 6)]


def test_a_released_attempt_is_taken_again_under_the_same_number_and_a_result_for_it_once_released_changes_nothing():
    queue = a_queue()
    in_flight_row(queue, attempts=1)
    queue.release(an_id(1), 1, NOW_S)
    with queue.claiming("shop", NOW_S) as claiming:
        assert claiming.take((an_id(1),), NOW_S) == {an_id(1): 1}
    assert queue.release(an_id(1), 1, NOW_S) == a_record(1, PENDING, 0, 500)
    assert queue.release(an_id(1), 1, NOW_S) is None
    assert queue.finish(an_id(1), 1, DELIVERED, 204, None, NOW_S) is None


def test_release_is_tried_once_so_a_write_that_did_land_is_never_made_a_second_time(monkeypatch):
    """`finish` tries again when the database does not answer. A release must not: had its first try landed with the
    answer lost, a second could put back the attempt another dispatcher has since taken under the same number."""
    queue = a_queue()
    in_flight_row(queue)
    paused = failing_commits(monkeypatch, 1)
    with pytest.raises(Unavailable):
        queue.release(an_id(1), 2, NOW_S)
    monkeypatch.undo()
    assert ((row(queue, 1).status, row(queue, 1).attempts), paused) == ((DELIVERING, 2), [])
