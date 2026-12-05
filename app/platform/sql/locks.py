from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool
from sqlmodel import create_engine

from app.kernel.errors import Unavailable
from app.platform.sql import Engine, Session

WAIT_AT_MOST = "30s"
MOST_IN_LINE = 10


class DbLocks:
    """Postgres advisory locks. Each has a connection of its own, so waiters cannot use up the pool, and only a few
    requests may queue for one key, so one busy app cannot tie up the threads that serve the others."""

    def __init__(self, url: str):
        self._engine = create_engine(url, poolclass=NullPool)
        self._in_line: Counter[str] = Counter()
        self._counting = Lock()

    @contextmanager
    def hold(self, key: str) -> Iterator[None]:
        with self._place_in_line(key):
            try:
                connection = self._engine.connect()
                connection.execute(text(f"SET lock_timeout = '{WAIT_AT_MOST}'"))
                connection.execute(text("SELECT pg_advisory_lock(hashtextextended(:key, 0))"), {"key": key})
            except DBAPIError as error:
                raise Unavailable("A lock could not be taken.") from error
            with connection:
                yield

    @contextmanager
    def _place_in_line(self, key: str) -> Iterator[None]:
        with self._counting:
            if self._in_line[key] >= MOST_IN_LINE:
                raise Unavailable("Too many changes are already waiting for this app.")
            self._in_line[key] += 1
        try:
            yield
        finally:
            with self._counting:
                self._in_line[key] -= 1


def xact_lock(session: Session, key: str) -> None:
    """Waits for the advisory lock on `key`, held until the session's transaction ends. SQLite has none to take."""
    if _postgres(session.get_bind()):
        session.exec(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), params={"key": key})


def try_xact_lock(session: Session, key: str) -> bool:
    """Takes the advisory lock on `key` until the transaction ends if no one holds it, without waiting; whether it was
    taken. On SQLite it always is."""
    if not _postgres(session.get_bind()):
        return True
    return bool(session.exec(text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"), params={"key": key}).scalar())


@contextmanager
def holding(engine: Engine, key: str) -> Iterator[bool]:
    """Tries the advisory lock on `key` on a connection of its own, without waiting, and yields whether it was taken; a
    lock taken is let go on exit. The lock outlives a transaction, so none is left open while it is held. A database
    that cannot be reached is `Unavailable`. On SQLite it always is taken."""
    if not _postgres(engine):
        yield True
        return
    try:
        connection = engine.connect()
    except DBAPIError as error:
        raise Unavailable("The database did not answer.") from error
    with connection:
        try:
            taken = bool(connection.execute(text("SELECT pg_try_advisory_lock(hashtextextended(:key, 0))"), {"key": key}).scalar())
            connection.commit()
        except DBAPIError as error:
            raise Unavailable("The database did not answer.") from error
        try:
            yield taken
        finally:
            if taken:
                _let_go(connection, key)


def _let_go(connection: Connection, key: str) -> None:
    """Lets the session's lock go; a connection that cannot is dropped rather than pooled, so the lock ends with it."""
    try:
        connection.execute(text("SELECT pg_advisory_unlock(hashtextextended(:key, 0))"), {"key": key})
        connection.commit()
    except DBAPIError as error:
        connection.invalidate()
        raise Unavailable("The database did not answer.") from error


def _postgres(bind: Engine | Connection) -> bool:
    return bind.dialect.name == "postgresql"
