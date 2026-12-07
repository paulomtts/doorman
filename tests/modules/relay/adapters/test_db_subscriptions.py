import pytest
from sqlmodel import SQLModel, select

from app.kernel.errors import Unavailable
from app.modules.relay.adapters import db_subscriptions
from app.modules.relay.adapters.db_subscriptions import DbSubscriptions
from app.modules.relay.domain.delivery import Subscription
from app.modules.relay.domain.errors import TooManySubscriptions
from app.platform.sql import Session, open_engine
from app.platform.sql.tables.relay import SubscriptionRow

PAID = ("billing", "invoice-paid")
WON = ("crm", "deal-won")


def subscriptions():
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return DbSubscriptions(engine)


def rows(held):
    with Session(held._engine) as session:
        return [(row.subscriber, row.publisher, row.event, row.endpoint) for row in session.exec(select(SubscriptionRow))]


def others(count):
    return tuple(("crm", f"e{number}") for number in range(count))


def test_put_writes_one_row_for_each_event_at_the_one_endpoint():
    held = subscriptions()
    held.put("shop", (PAID, WON), "jobs")
    assert held.of("shop") == (Subscription(*PAID, "shop", "jobs"), Subscription(*WON, "shop", "jobs"))


def test_put_twice_keeps_one_row():
    held = subscriptions()
    held.put("shop", (PAID,), "jobs")
    held.put("shop", (PAID, PAID), "jobs")
    assert rows(held) == [("shop", *PAID, "jobs")]


def test_put_again_with_another_endpoint_moves_it():
    held = subscriptions()
    held.put("shop", (PAID, WON), "jobs")
    held.put("shop", (PAID,), "billing")
    assert held.get("shop", *PAID) == Subscription(*PAID, "shop", "billing")
    assert held.get("shop", *WON) == Subscription(*WON, "shop", "jobs")


def test_the_200th_is_written_and_the_201st_raises():
    held = subscriptions()
    held.put("shop", others(199), "jobs")
    held.put("shop", (PAID,), "jobs")
    with pytest.raises(TooManySubscriptions):
        held.put("shop", (WON,), "jobs")
    assert len(held.of("shop")) == 200
    held.put("shop", (PAID,), "billing")
    held.put("crm", (PAID,), "jobs")
    assert held.get("shop", *PAID).endpoint == "billing"


def test_a_list_past_the_cap_writes_none_of_it():
    held = subscriptions()
    held.put("shop", others(199), "jobs")
    with pytest.raises(TooManySubscriptions):
        held.put("shop", (PAID, WON), "billing")
    assert (len(held.of("shop")), held.get("shop", *PAID)) == (199, None)
    assert {subscription.endpoint for subscription in held.of("shop")} == {"jobs"}


def test_remove_takes_away_only_that_one_and_a_missing_one_is_no_error():
    held = subscriptions()
    held.put("shop", (PAID, WON), "jobs")
    held.put("crm", (PAID,), "jobs")
    held.remove("shop", *PAID)
    held.remove("shop", *PAID)
    held.remove("desk", "nobody", "nothing")
    assert sorted(rows(held)) == [("crm", *PAID, "jobs"), ("shop", *WON, "jobs")]


def test_to_lists_the_subscribers_of_one_event():
    held = subscriptions()
    held.put("shop", (PAID, WON), "jobs")
    held.put("crm", (PAID,), "billing")
    assert held.to(*PAID) == (Subscription(*PAID, "crm", "billing"), Subscription(*PAID, "shop", "jobs"))
    assert held.to("billing", "refunded") == ()


def test_of_lists_the_app_s_own_in_order():
    held = subscriptions()
    held.put("shop", (WON, PAID), "jobs")
    held.put("crm", (PAID,), "jobs")
    assert [(s.publisher, s.event) for s in held.of("shop")] == [PAID, WON]
    assert held.of("desk") == ()
    assert held.get("desk", *PAID) is None


def test_put_and_remove_hold_the_subscriber_s_lock(monkeypatch):
    held, taken = subscriptions(), []
    monkeypatch.setattr(db_subscriptions, "xact_lock", lambda session, key: taken.append(key))
    held.put("shop", (PAID,), "jobs")
    held.remove("shop", *PAID)
    assert taken == ["subscriptions:shop", "subscriptions:shop"]


def test_a_row_another_request_wrote_first_is_moved_not_a_failure(monkeypatch):
    """Another request wrote the row after this one read what the subscriber holds: the insert is refused, rolled back
    and the put is tried again, which then finds the row and moves it."""
    held = subscriptions()
    held.put("shop", (PAID,), "jobs")
    read = held._held
    calls = []

    def missed_once(session, subscriber):
        calls.append(subscriber)
        return {} if len(calls) == 1 else read(session, subscriber)

    monkeypatch.setattr(held, "_held", missed_once)
    held.put("shop", (PAID,), "billing")
    assert (rows(held), len(calls)) == ([("shop", *PAID, "billing")], 2)


def test_a_database_that_cannot_be_reached_is_unavailable(tmp_path):
    held = DbSubscriptions(open_engine(f"sqlite:///{tmp_path}/missing/relay.db"))
    for call in (
        lambda: held.put("shop", (PAID,), "jobs"),
        lambda: held.remove("shop", *PAID),
        lambda: held.of("shop"),
        lambda: held.to(*PAID),
        lambda: held.get("shop", *PAID),
    ):
        with pytest.raises(Unavailable):
            call()
