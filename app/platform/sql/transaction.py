from collections.abc import Iterable, Iterator
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, InterfaceError, OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlmodel import SQLModel

from app.kernel.errors import Unavailable
from app.platform.sql import Engine, Session

LONGEST_LOCK_WAIT = "5s"


@contextmanager
def transaction(engine: Engine) -> Iterator[Session]:
    """A session whose work is committed on exit, or rolled back when the block raises. A database that cannot be
    reached, or whose pool has no connection free in time, raises `Unavailable`; any other database error, such as a
    broken constraint, is raised as it is. On Postgres a lock is waited for at most `LONGEST_LOCK_WAIT`, so a stalled
    holder cannot tie up the pool: the wait then fails as a database error, and so as `Unavailable`."""
    try:
        with Session(engine) as session:
            if engine.dialect.name == "postgresql":
                session.exec(text(f"SET LOCAL lock_timeout = '{LONGEST_LOCK_WAIT}'"))
            yield session
            session.commit()
    except (OperationalError, InterfaceError, PoolTimeout) as error:
        raise Unavailable("The database did not answer.") from error


def written(session: Session, rows: Iterable[SQLModel]) -> bool:
    """Writes the rows at once; False, with the transaction rolled back, when a unique key refuses one because another
    request wrote it first. The session may go on in a new transaction."""
    session.add_all(rows)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        return False
    return True
