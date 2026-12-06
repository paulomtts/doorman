from sqlalchemy import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine

__all__ = ["Engine", "Session", "open_engine"]

LONGEST_CONNECT = 5
"""Seconds a new connection may take."""
LONGEST_STATEMENT = "60s"
"""How long one statement may run before Postgres cancels it."""
KEEPALIVE = {"keepalives": 1, "keepalives_idle": 10, "keepalives_interval": 5, "keepalives_count": 3, "tcp_user_timeout": 30_000}
"""A connection whose other end stopped answering is dropped within about half a minute, rather than waited on."""


def open_engine(url: str, *, pool_size: int | None = None, bounded: bool = False) -> Engine:
    """A SQLite URL keeps one shared connection, so an in-memory database lasts as long as the engine. On Postgres,
    `pool_size` holds that many connections and no more; `bounded` limits how long a connection may take to open
    (`LONGEST_CONNECT`), a statement may run (`LONGEST_STATEMENT`) and a dead connection may go unnoticed, so a loop
    that must go on never waits on the database for ever."""
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    sized = {} if pool_size is None else {"pool_size": pool_size, "max_overflow": 0}
    limits = {"connect_timeout": LONGEST_CONNECT, "options": f"-c statement_timeout={LONGEST_STATEMENT}", **KEEPALIVE} if bounded else {}
    return create_engine(url, pool_pre_ping=True, connect_args=limits, **sized)
