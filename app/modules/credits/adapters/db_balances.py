from collections.abc import Mapping
from typing import Literal

from sqlmodel import col, delete, func, select

from app.kernel.logic.refill import MICRO, refilled, resettled
from app.kernel.refill import Refill
from app.modules.credits.domain.errors import BalanceMissing, OverCapacity, TooManyBalances
from app.modules.credits.domain.published import MOST_A_PAGE, MOST_BALANCES, Answer, Balance
from app.platform.sql import Engine, Session
from app.platform.sql.balances import charge, give, remember, remembered, take
from app.platform.sql.locks import xact_lock
from app.platform.sql.tables.credits import BalanceRow
from app.platform.sql.transaction import transaction

STEPS = {"take": take, "give": give, "charge": charge}


class DbBalances:
    """Balances in the database, one transaction a call."""

    def __init__(self, engine: Engine):
        self._engine = engine

    def create(self, app: str, names: tuple[str, ...], capacity: int, refill: Refill, start: int | None, now: int) -> None:
        names = tuple(dict.fromkeys(names))
        with transaction(self._engine) as session:
            xact_lock(session, f"balances:{app}")
            rows = self._rows(session, app, names)
            if any(name not in rows for name in names):
                held = session.exec(select(func.count()).select_from(BalanceRow).where(col(BalanceRow.app) == app)).one()
                if held + sum(1 for name in names if name not in rows) > MOST_BALANCES:
                    raise TooManyBalances()
            for name in names:
                row = rows.get(name)
                if row is None:
                    amount = capacity if start is None else start
                    row = BalanceRow(
                        app=app, name=name, amount=amount, capacity=capacity, mode=refill.mode, refill_amount=0, refill_per=0, at=now
                    )
                else:
                    row.amount, row.at = resettled(row.amount, row.capacity, self._refill(row), row.at, now, capacity, refill)
                row.capacity, row.mode, row.refill_amount, row.refill_per = capacity, refill.mode, refill.amount, refill.per
                session.add(row)

    def move(self, app: str, kind: Literal["take", "give", "charge"], amounts: Mapping[str, int], key: str | None, now: int) -> Answer:
        with transaction(self._engine) as session:
            if key is not None and (held := remembered(session, app, key, now // MICRO)) is not None:
                return self._answer(held)
            moved = STEPS[kind](session, app, amounts, now)
            if moved.missing:
                raise BalanceMissing(moved.missing)
            if moved.over:
                raise OverCapacity(moved.over)
            answer = Answer(moved.ok, moved.left, moved.retry_after)
            if key is None or not moved.ok:
                return answer
            stored = {"ok": True, "left": moved.left, "retry_after": None}
            if remember(session, app, key, stored, now // MICRO):
                return answer
            session.rollback()
            held = remembered(session, app, key, now // MICRO)
        return self._answer(held) if held is not None else self.move(app, kind, amounts, key, now)

    def read(self, app: str, names: tuple[str, ...], now: int) -> tuple[Balance, ...]:
        with transaction(self._engine) as session:
            rows = self._rows(session, app, names, lock=False)
            missing = tuple(name for name in dict.fromkeys(names) if name not in rows)
            if missing:
                raise BalanceMissing(missing)
            return tuple(self._balance(rows[name], now) for name in names)

    def page(self, app: str, prefix: str, after: str | None, now: int) -> tuple[Balance, ...]:
        statement = select(BalanceRow).where(col(BalanceRow.app) == app, col(BalanceRow.name).startswith(prefix, autoescape=True))
        if after is not None:
            statement = statement.where(col(BalanceRow.name) > after)
        with transaction(self._engine) as session:
            rows = session.exec(statement.order_by(col(BalanceRow.name)).limit(MOST_A_PAGE + 1)).all()
            return tuple(self._balance(row, now) for row in rows)

    def delete(self, app: str, names: tuple[str, ...]) -> None:
        """Deletes only the rows it locked: one another request made meanwhile is kept."""
        with transaction(self._engine) as session:
            locked = self._rows(session, app, names)
            if locked:
                session.exec(delete(BalanceRow).where(col(BalanceRow.app) == app, col(BalanceRow.name).in_(list(locked))))

    def _rows(self, session: Session, app: str, names: tuple[str, ...], lock: bool = True) -> dict[str, BalanceRow]:
        """The app's rows named, locked in name order unless only read. Every writer takes its locks in one order: a
        create the app's advisory lock before any row, then each writer (create, move, delete) its rows by name."""
        statement = select(BalanceRow).where(col(BalanceRow.app) == app, col(BalanceRow.name).in_(names)).order_by(col(BalanceRow.name))
        found = session.exec(statement.with_for_update() if lock else statement).all()
        return {row.name: row for row in found}

    def _refill(self, row: BalanceRow) -> Refill:
        return Refill(row.mode, row.refill_amount, row.refill_per)

    def _balance(self, row: BalanceRow, now: int) -> Balance:
        refill = self._refill(row)
        return Balance(row.name, refilled(row.amount, row.capacity, refill, row.at, now)[0], row.capacity, refill)

    def _answer(self, stored: dict) -> Answer:
        return Answer(stored["ok"], stored["left"], stored.get("retry_after"))
