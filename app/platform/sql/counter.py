from sqlalchemy.dialects import postgresql, sqlite
from sqlmodel import col, delete

from app.platform.sql import Engine, Session
from app.platform.sql.tables.rate_limits import HitRow


def increment(engine: Engine, key: str, window: int) -> int:
    """Adds one hit and returns the window's total, in one statement so concurrent requests cannot both read the old count."""
    insert = postgresql.insert if engine.dialect.name == "postgresql" else sqlite.insert
    table = HitRow.__table__
    statement = (
        insert(table)
        .values(key=key, window=window, count=1)
        .on_conflict_do_update(index_elements=[table.c.key, table.c.window], set_={"count": table.c.count + 1})
        .returning(table.c.count)
    )
    with Session(engine) as session:
        total = session.exec(statement).one()[0]
        if total == 1:
            session.exec(delete(HitRow).where(col(HitRow.window) < window - 1))
        session.commit()
    return total
