from sqlalchemy import Engine
from sqlalchemy.pool import StaticPool
from sqlmodel import Session, create_engine

__all__ = ["Engine", "Session", "open_engine"]


def open_engine(url: str) -> Engine:
    """A SQLite URL keeps one shared connection, so an in-memory database lasts as long as the engine."""
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, poolclass=StaticPool)
    return create_engine(url, pool_pre_ping=True)
