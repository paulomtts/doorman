from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.pool import NullPool
from sqlmodel import create_engine

from app.kernel.errors import Unavailable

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
