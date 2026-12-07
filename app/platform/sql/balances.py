"""The step every change of a credit balance goes through, inside a transaction the caller holds: lock the rows named,
refill each as of now, take, give or charge, and write them only when the change goes through."""

from collections.abc import Mapping
from dataclasses import dataclass, field

from sqlalchemy.dialects import postgresql, sqlite
from sqlmodel import col, delete, select

from app.kernel.logic.refill import refilled, wait_for
from app.kernel.refill import Refill
from app.platform.sql import Session
from app.platform.sql.tables.credits import BalanceRow, CreditKeyRow

KEPT_FOR = 24 * 60 * 60
"""Seconds a key's answer is kept."""


@dataclass(frozen=True)
class Moved:
    """What a step found in the rows and left in them: the amount of each balance named after the step (as of now
    when it was refused), and the names that stopped it: those with no row, those a take asks more of than they can
    ever hold, and those holding less than a take asks, each with its seconds to wait (None when it never fills
    enough by itself)."""

    left: dict[str, int]
    missing: tuple[str, ...] = ()
    over: tuple[str, ...] = ()
    short: Mapping[str, int | None] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        """Whether the step went through and was written."""
        return not (self.missing or self.over or self.short)

    @property
    def retry_after(self) -> int | None:
        """The seconds until every short balance holds enough, None when one never will by itself or none is short."""
        waits = list(self.short.values())
        return None if not waits or None in waits else max(wait for wait in waits if wait is not None)


def take(session: Session, app: str, amounts: Mapping[str, int], now: int, *, skip_missing: bool = False) -> Moved:
    """All or nothing: refused when an amount is above a capacity, or when any balance holds less than its amount, then
    with the seconds until all of the short ones hold enough (None when one never will by itself)."""
    rows, missing = _locked(session, app, amounts, skip_missing)
    if missing:
        return Moved({}, missing=missing)
    held = _refilled(rows, now)
    left = {name: amount for name, (amount, _) in held.items()}
    over = tuple(name for name, row in rows.items() if amounts[name] > row.capacity)
    if over:
        return Moved(left, over=over)
    short = {name: _wait(row, amounts[name], now) for name, row in rows.items() if left[name] < amounts[name]}
    if short:
        return Moved(left, short=short)
    return _write(rows, held, {name: left[name] - amounts[name] for name in rows})


def give(session: Session, app: str, amounts: Mapping[str, int], now: int, *, skip_missing: bool = False) -> Moved:
    """Adds each amount, stopping at the balance's capacity."""
    rows, missing = _locked(session, app, amounts, skip_missing)
    if missing:
        return Moved({}, missing=missing)
    held = _refilled(rows, now)
    return _write(rows, held, {name: min(held[name][0] + amounts[name], row.capacity) for name, row in rows.items()})


def charge(session: Session, app: str, amounts: Mapping[str, int], now: int) -> Moved:
    """Subtracts each amount, below zero if need be."""
    rows, missing = _locked(session, app, amounts, False)
    if missing:
        return Moved({}, missing=missing)
    held = _refilled(rows, now)
    return _write(rows, held, {name: held[name][0] - amounts[name] for name in rows})


def remembered(session: Session, app: str, key: str, now: int) -> dict | None:
    """The answer kept under the app's key, if it was written under a day before `now` (epoch seconds)."""
    return session.exec(
        select(CreditKeyRow.answer).where(col(CreditKeyRow.app) == app, col(CreditKeyRow.key) == key, col(CreditKeyRow.at) > now - KEPT_FOR)
    ).first()


def remember(session: Session, app: str, key: str, answer: dict, now: int) -> bool:
    """Keeps the answer under the app's key, clearing one kept a day or more before; False, writing nothing, when
    another request holds the key."""
    session.exec(
        delete(CreditKeyRow).where(col(CreditKeyRow.app) == app, col(CreditKeyRow.key) == key, col(CreditKeyRow.at) <= now - KEPT_FOR)
    )
    insert = postgresql.insert if session.get_bind().dialect.name == "postgresql" else sqlite.insert
    table = CreditKeyRow.__table__
    statement = (
        insert(table)
        .values(app=app, key=key, answer=answer, at=now)
        .on_conflict_do_nothing(index_elements=[table.c.app, table.c.key])
        .returning(table.c.key)
    )
    return session.exec(statement).first() is not None


def forget_keys(session: Session, before: int) -> None:
    """Clears every key written before `before`, in epoch seconds."""
    session.exec(delete(CreditKeyRow).where(col(CreditKeyRow.at) < before))


def _locked(session: Session, app: str, amounts: Mapping[str, int], skip_missing: bool) -> tuple[dict[str, BalanceRow], tuple[str, ...]]:
    """The app's rows named, locked in name order so two steps over the same names cannot wait on each other, and
    the names with no row (none when they are to be skipped)."""
    found = session.exec(
        select(BalanceRow)
        .where(col(BalanceRow.app) == app, col(BalanceRow.name).in_(list(amounts)))
        .order_by(col(BalanceRow.name))
        .with_for_update()
    ).all()
    by_name = {row.name: row for row in found}
    rows = {name: by_name[name] for name in amounts if name in by_name}
    missing = () if skip_missing else tuple(name for name in amounts if name not in by_name)
    return rows, missing


def _refill(row: BalanceRow) -> Refill:
    return Refill(row.mode, row.refill_amount, row.refill_per)


def _refilled(rows: dict[str, BalanceRow], now: int) -> dict[str, tuple[int, int]]:
    """Each row's amount as of `now` and its new refill clock."""
    return {name: refilled(row.amount, row.capacity, _refill(row), row.at, now) for name, row in rows.items()}


def _wait(row: BalanceRow, wanted: int, now: int) -> int | None:
    return wait_for(row.amount, wanted, row.capacity, _refill(row), row.at, now)


def _write(rows: dict[str, BalanceRow], held: dict[str, tuple[int, int]], left: dict[str, int]) -> Moved:
    """Sets each row to its new amount and refill clock; the session writes them when it flushes."""
    for name, row in rows.items():
        row.amount, row.at = left[name], held[name][1]
    return Moved(left)
