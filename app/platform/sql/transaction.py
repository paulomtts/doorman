from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import text
from sqlalchemy.exc import InterfaceError, OperationalError

from app.kernel.errors import Unavailable
from app.platform.sql import Engine, Session

LONGEST_LOCK_WAIT = "5s"


@contextmanager
def transaction(engine: Engine) -> Iterator[Session]:
    """A session whose work is committed on exit, or rolled back when the block raises. A database that cannot be
    reached raises `Unavailable`; any other database error, such as a broken constraint, is raised as it is. On
    Postgres a lock is waited for at most `LONGEST_LOCK_WAIT`, so a stalled holder cannot tie up the pool: the wait
    then fails as a database error, and so as `Unavailable`."""
    try:
        with Session(engine) as session:
            if engine.dialect.name == "postgresql":
                session.exec(text(f"SET LOCAL lock_timeout = '{LONGEST_LOCK_WAIT}'"))
            yield session
            session.commit()
    except (OperationalError, InterfaceError) as error:
        raise Unavailable("The database did not answer.") from error
