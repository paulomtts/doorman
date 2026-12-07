import pytest
from sqlalchemy import event, text
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable
from sqlmodel import SQLModel, delete, select

from app.kernel.errors import Unavailable
from app.kernel.refill import Refill
from app.modules.credits.adapters import db_balances
from app.modules.credits.adapters.db_balances import DbBalances
from app.modules.credits.domain.errors import BalanceMissing, OverCapacity, TooManyBalances
from app.modules.credits.domain.published import Answer, Balance
from app.platform.sql import Session, open_engine
from app.platform.sql.balances import forget_keys, take
from app.platform.sql.tables.credits import BalanceRow, CreditKeyRow
from app.platform.sql.transaction import transaction
from tests.modules.credits.builders import HOURLY_100, NOW_MICRO

T = NOW_MICRO
SECOND = 1_000_000
DAY = 24 * 60 * 60 * SECOND


def an_engine():
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return engine


def balances_of(*names, capacity=10, refill=Refill(), start=None, app="billing"):
    """`DbBalances` over a fresh database, holding `names` for `app`, made at `T`."""
    balances = DbBalances(an_engine())
    if names:
        balances.create(app, names, capacity, refill, start, T)
    return balances


def row(balances, name, app="billing"):
    with Session(balances._engine) as session:
        return session.get(BalanceRow, (app, name))


def test_a_take_is_all_or_nothing_across_balances():
    balances = balances_of("a", capacity=5)
    balances.create("billing", ("b",), 5, Refill(), 0, T)
    answer = balances.move("billing", "take", {"a": 1, "b": 1}, None, T)
    assert answer == Answer(False, {"a": 5, "b": 0}, None)
    assert (row(balances, "a").amount, row(balances, "b").amount) == (5, 0)


def test_refill_is_written_with_the_take():
    balances = balances_of("a", capacity=100, refill=HOURLY_100, start=0)
    answer = balances.move("billing", "take", {"a": 1}, None, T + 36 * SECOND)
    assert answer == Answer(True, {"a": 0})
    assert (row(balances, "a").amount, row(balances, "a").at) == (0, T + 36 * SECOND)


def test_a_short_take_waits_only_for_the_balances_that_are_short():
    balances = balances_of("a", capacity=10, start=5)
    balances.create("billing", ("b",), 100, HOURLY_100, 0, T)
    assert balances.move("billing", "take", {"a": 1, "b": 1}, None, T).retry_after == 36


def test_a_take_of_more_than_a_capacity_or_of_a_missing_name_changes_nothing():
    balances = balances_of("a", capacity=5)
    with pytest.raises(OverCapacity) as over:
        balances.move("billing", "take", {"a": 6}, None, T)
    with pytest.raises(BalanceMissing) as missing:
        balances.move("billing", "take", {"a": 1, "nope": 1}, None, T)
    assert (over.value.names, missing.value.names, row(balances, "a").amount) == (("a",), ("nope",), 5)


def test_a_give_stops_at_capacity_and_a_charge_goes_below_zero():
    balances = balances_of("a", capacity=10, start=8)
    assert balances.move("billing", "give", {"a": 5}, None, T) == Answer(True, {"a": 10})
    assert balances.move("billing", "charge", {"a": 15}, None, T) == Answer(True, {"a": -5})
    assert row(balances, "a").amount == -5


def test_the_same_key_changes_nothing_the_second_time():
    balances = balances_of("a")
    first = balances.move("billing", "take", {"a": 3}, "k", T)
    again = balances.move("billing", "charge", {"a": 5}, "k", T + SECOND)
    assert (first, again, row(balances, "a").amount) == (Answer(True, {"a": 7}), Answer(True, {"a": 7}), 7)


def test_a_refused_take_is_not_remembered():
    balances = balances_of("a", capacity=5, start=0)
    balances.move("billing", "take", {"a": 1}, "k", T)
    balances.move("billing", "give", {"a": 2}, None, T)
    assert balances.move("billing", "take", {"a": 1}, "k", T) == Answer(True, {"a": 1})


def test_a_key_older_than_a_day_is_cleared_and_moves_again():
    balances = balances_of("a")
    balances.move("billing", "take", {"a": 1}, "k", T)
    assert balances.move("billing", "take", {"a": 1}, "k", T + DAY - SECOND) == Answer(True, {"a": 9})
    assert balances.move("billing", "take", {"a": 1}, "k", T + DAY) == Answer(True, {"a": 8})
    with Session(balances._engine) as session:
        assert session.get(CreditKeyRow, ("billing", "k")).at == (T + DAY) // SECOND


def test_two_apps_may_use_the_same_key_and_the_same_name():
    balances = balances_of("a")
    balances.create("reports", ("a",), 20, Refill(), None, T)
    assert balances.move("billing", "take", {"a": 1}, "k", T) == Answer(True, {"a": 9})
    assert balances.move("reports", "take", {"a": 1}, "k", T) == Answer(True, {"a": 19})
    assert (row(balances, "a").amount, row(balances, "a", "reports").amount) == (9, 19)


def test_a_key_taken_by_another_request_first_returns_that_answer(monkeypatch):
    """Another request took 1 from 5 under `k` after this one looked the key up and before it wrote: the insert of
    the key finds it held, this move is rolled back, and the other's answer is returned."""
    balances = balances_of("a", capacity=5, start=4)
    with Session(balances._engine) as session:
        session.add(CreditKeyRow(app="billing", key="k", answer={"ok": True, "left": {"a": 4}, "retry_after": None}, at=T // SECOND))
        session.commit()
    looked_up = []
    remembered = db_balances.remembered

    def not_yet_there(session, app, key, now):
        if not looked_up:
            looked_up.append(key)
            return None
        return remembered(session, app, key, now)

    monkeypatch.setattr(db_balances, "remembered", not_yet_there)
    assert balances.move("billing", "take", {"a": 1}, "k", T) == Answer(True, {"a": 4})
    assert row(balances, "a").amount == 4


def test_create_keeps_an_existing_amount_and_counts_only_new_balances(monkeypatch):
    monkeypatch.setattr(db_balances, "MOST_BALANCES", 2)
    balances = balances_of("a", "b")
    balances.move("billing", "take", {"a": 4}, None, T)
    balances.create("billing", ("a", "b"), 10, Refill(), None, T)
    assert row(balances, "a").amount == 6
    with pytest.raises(TooManyBalances):
        balances.create("billing", ("c",), 10, Refill(), None, T)
    assert row(balances, "c") is None


def test_create_resettles_an_existing_balance():
    balances = balances_of("a", capacity=10)
    balances.create("billing", ("a",), 4, Refill(), 0, T + SECOND)
    assert balances.read("billing", ("a",), T + SECOND) == (Balance("a", 4, 4, Refill()),)


def test_names_with_odd_characters_and_literal_prefixes():
    names = ("a/b", "50%_off", "ação 1", "50x1off")
    balances = balances_of(*names)
    for name in names:
        assert balances.move("billing", "take", {name: 1}, None, T) == Answer(True, {name: 9})
    assert balances.read("billing", names, T) == tuple(Balance(name, 9, 10, Refill()) for name in names)
    assert [balance.name for balance in balances.page("billing", "50%_", None, T)] == ["50%_off"]
    balances.delete("billing", names)
    assert balances.page("billing", "", None, T) == ()


def test_a_page_is_in_name_order_after_a_name():
    balances = balances_of("c", "a", "d", "b")
    balances.create("reports", ("bb",), 10, Refill(), None, T)
    assert [balance.name for balance in balances.page("billing", "", "a", T)] == ["b", "c", "d"]


def test_a_page_holds_one_more_than_a_page():
    balances = balances_of(*(f"n{index:03}" for index in range(102)))
    assert len(balances.page("billing", "n", None, T)) == 101


def test_a_read_is_refilled_as_of_now_and_names_what_is_missing():
    balances = balances_of("a", capacity=100, refill=HOURLY_100, start=0)
    assert balances.read("billing", ("a",), T + 72 * SECOND) == (Balance("a", 2, 100, HOURLY_100),)
    with pytest.raises(BalanceMissing) as missing:
        balances.read("billing", ("a", "b"), T)
    assert missing.value.names == ("b",)


def test_a_delete_passes_over_a_missing_name():
    balances = balances_of("a")
    balances.delete("billing", ("a", "b"))
    assert row(balances, "a") is None


def test_a_database_that_does_not_answer_is_unavailable(tmp_path):
    engine = open_engine(f"sqlite:///{tmp_path / 'missing' / 'doorman.db'}")
    with pytest.raises(Unavailable):
        DbBalances(engine).read("billing", ("a",), T)


def test_a_step_may_skip_the_names_with_no_balance():
    balances = balances_of("a")
    with transaction(balances._engine) as session:
        moved = take(session, "billing", {"a": 1, "nope": 1}, T, skip_missing=True)
    assert (moved.ok, moved.left, moved.missing, row(balances, "a").amount) == (True, {"a": 9}, (), 9)


def test_a_short_take_that_never_refills_enough_has_no_wait():
    balances = balances_of("a", capacity=5, start=0)
    balances.create("billing", ("b",), 100, HOURLY_100, 0, T)
    assert balances.move("billing", "take", {"a": 1, "b": 1}, None, T) == Answer(False, {"a": 0, "b": 0}, None)


def test_keys_written_before_a_time_are_forgotten():
    balances = balances_of("a")
    balances.move("billing", "take", {"a": 1}, "old", T)
    balances.move("billing", "take", {"a": 1}, "new", T + SECOND)
    with transaction(balances._engine) as session:
        forget_keys(session, (T + SECOND) // SECOND)
    with Session(balances._engine) as session:
        assert [stored.key for stored in session.exec(select(CreditKeyRow)).all()] == ["new"]


def statements_of(engine):
    """Records each statement sent; a `SET LOCAL`, which SQLite does not know, is recorded and sent as `SELECT 1`."""
    sent = []

    def record(connection, cursor, statement, parameters, context, executemany):
        sent.append(statement)
        return ("SELECT 1", ()) if statement.startswith("SET LOCAL") else (statement, parameters)

    event.listen(engine, "before_cursor_execute", record, retval=True)
    return sent


@pytest.mark.parametrize("dialect, bounded", [("postgresql", True), ("sqlite", False)], ids=["postgres", "sqlite"])
def test_a_transaction_bounds_its_lock_waits_on_postgres_only(monkeypatch, dialect, bounded):
    engine = an_engine()
    sent = statements_of(engine)
    monkeypatch.setattr(engine.dialect, "name", dialect)
    with transaction(engine) as session:
        session.exec(text("SELECT 2"))
    assert ("SET LOCAL lock_timeout = '5s'" in sent, sent[-1]) == (bounded, "SELECT 2")


def spied(monkeypatch):
    """The steps a call takes: each select of rows (with whether it locks them), the advisory lock, each delete."""
    taken = []
    rows = DbBalances._rows

    def select_rows(self, session, app, wanted, lock=True):
        taken.append(("select", lock))
        return rows(self, session, app, wanted, lock)

    def record_deletes(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("DELETE"):
            taken.append("delete")

    monkeypatch.setattr(DbBalances, "_rows", select_rows)
    monkeypatch.setattr(db_balances, "xact_lock", lambda session, key: taken.append("advisory lock"))
    return taken, record_deletes


@pytest.mark.parametrize("names", [("a", "c"), ("a",)], ids=["a new name", "no new name"])
def test_create_locks_the_app_before_any_row(monkeypatch, names):
    balances = balances_of("a")
    taken, _ = spied(monkeypatch)
    balances.create("billing", names, 10, Refill(), None, T)
    assert taken == ["advisory lock", ("select", True)]


def test_a_delete_locks_its_rows_in_name_order_before_deleting(monkeypatch):
    balances = balances_of("a", "b")
    taken, record_deletes = spied(monkeypatch)
    event.listen(balances._engine, "before_cursor_execute", record_deletes)
    balances.delete("billing", ("b", "a"))
    assert (taken, balances.page("billing", "", None, T)) == ([("select", True), "delete"], ())


def test_a_delete_deletes_only_the_rows_it_locked(monkeypatch):
    """A balance made by another request after the delete locked its rows (here `b`, made as the rows are read) was not
    locked by the delete, and is kept."""
    balances = balances_of("a")
    rows = DbBalances._rows

    def made_meanwhile(self, session, app, names, lock=True):
        found = rows(self, session, app, names, lock)
        session.add(BalanceRow(app="billing", name="b", amount=1, capacity=1, mode="never", refill_amount=0, refill_per=0, at=T))
        session.flush()
        return found

    monkeypatch.setattr(DbBalances, "_rows", made_meanwhile)
    balances.delete("billing", ("a", "b"))
    assert (row(balances, "a"), row(balances, "b").amount) == (None, 1)


def test_a_balance_deleted_while_create_waits_for_the_app_is_made_anew(monkeypatch):
    """Another request deletes `a` and commits while this create waits for the app's lock: the create reads the rows
    only once it holds the lock, so it makes `a` anew within the ceiling instead of inserting a name twice."""
    monkeypatch.setattr(db_balances, "MOST_BALANCES", 1)
    balances = balances_of("a", start=3)

    def deleted_meanwhile(session, key):
        session.exec(delete(BalanceRow).where(BalanceRow.app == "billing", BalanceRow.name == "a"))

    monkeypatch.setattr(db_balances, "xact_lock", deleted_meanwhile)
    balances.create("billing", ("a",), 10, Refill(), None, T)
    assert row(balances, "a").amount == 10


def test_balance_names_are_ordered_as_bytes_on_postgres_as_python_sorts_them():
    """Rows are locked in the database's order of names and in Python's elsewhere: with any collation but "C", `B` and
    `a` would be locked in opposite orders by two steps over the same balances, and could deadlock."""
    created = str(CreateTable(BalanceRow.__table__).compile(dialect=postgresql.dialect()))
    assert 'name VARCHAR COLLATE "C" NOT NULL' in created
    assert sorted(["a", "B", "é", "Z"]) == ["B", "Z", "a", "é"]
