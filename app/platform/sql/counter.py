from sqlalchemy.dialects import postgresql, sqlite
from sqlmodel import col, delete

from app.platform.sql import Engine, Session
from app.platform.sql.tables.rate_limits import HitRow

KEPT_FOR = 2 * 24 * 60 * 60


def increment(engine: Engine, key: str, window: int, amount: int = 1) -> int:
    """Adds `amount` (negative to give some back) and returns the window's total, in one statement so concurrent
    requests cannot both read the old count.

    `window` is the window's start in epoch seconds. When a window starts, rows from over two days before it go, so
    windows of different lengths (a minute, a day) can share the table without one clearing the other's counts.
    """
    insert = postgresql.insert if engine.dialect.name == "postgresql" else sqlite.insert
    table = HitRow.__table__
    statement = (
        insert(table)
        .values(key=key, window=window, count=amount)
        .on_conflict_do_update(index_elements=[table.c.key, table.c.window], set_={"count": table.c.count + amount})
        .returning(table.c.count)
    )
    with Session(engine) as session:
        total = session.exec(statement).one()[0]
        if total == amount:
            session.exec(delete(HitRow).where(col(HitRow.window) < window - KEPT_FOR))
        session.commit()
    return total
