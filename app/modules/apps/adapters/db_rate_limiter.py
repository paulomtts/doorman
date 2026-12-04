from app.platform.sql import Engine
from app.platform.sql.counter import increment


class DbRateLimiter:
    def __init__(self, engine: Engine):
        self._engine = engine

    def hit(self, key: str, window: int) -> int:
        return increment(self._engine, key[:200], window)
