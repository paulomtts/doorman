"""Where `doorman.sessions` keeps signed-in people's tokens: any object with four async methods, in memory by default."""

import time
from typing import Protocol


class Store(Protocol):
    """A key-value store with expiry, shared by every process of the app when there are several (Redis, a database
    table). It holds people's tokens, so it is as sensitive as the app's secret. Keys are digests, never session IDs.

    `replace` must check and write in one step, as one command or one statement, never a read then a write: a renewal
    writes its tokens back with it, so a session another process ended meanwhile stays ended.

    Example:
        ```python
        class RedisStore:
            async def get(self, key: str) -> str | None:
                return await redis.get(key)

            async def set(self, key: str, value: str, seconds: int) -> None:
                await redis.set(key, value, ex=seconds)

            async def delete(self, key: str) -> None:
                await redis.delete(key)

            async def replace(self, key: str, value: str, seconds: int) -> bool:
                return bool(await redis.set(key, value, ex=seconds, xx=True))

        doorman = Doorman(definition, store=RedisStore())
        ```
    """

    async def get(self, key: str) -> str | None:
        """The value, or `None` when there is none or it expired."""
        ...

    async def set(self, key: str, value: str, seconds: int) -> None:
        """Keeps `value` for `seconds`, replacing any value the key had."""
        ...

    async def delete(self, key: str) -> None:
        """Forgets the key; nothing happens when there is none."""
        ...

    async def replace(self, key: str, value: str, seconds: int) -> bool:
        """Keeps `value` for `seconds` only if the key holds a value that has not expired, in one step that no other
        process's `delete` can come between, and says whether it did. A key with no value is left without one."""
        ...


class MemoryStore:
    """The default `Store`: in this process only. A restart signs everyone out of the app, though Keycloak's own
    session usually signs them back in without a password; several processes need a shared `Store` instead.

    It keeps at most `most` values: when full, it drops what expired, then the values set longest ago, so a flood of
    sign-ins cannot grow it without end."""

    def __init__(self, most: int = 100_000) -> None:
        if most < 1:
            raise ValueError("A MemoryStore keeps at least one value.")
        self._kept: dict[str, tuple[str, float]] = {}
        self._most = most

    def __repr__(self) -> str:
        return f"MemoryStore(size={self.size})"

    @property
    def size(self) -> int:
        """How many values are kept and not yet expired."""
        self._drop_expired()
        return len(self._kept)

    async def get(self, key: str) -> str | None:
        """The value, or `None` when there is none or it expired."""
        value, until = self._kept.get(key, (None, 0.0))
        if value is None or time.monotonic() >= until:
            self._kept.pop(key, None)
            return None
        return value

    async def set(self, key: str, value: str, seconds: int) -> None:
        """Keeps `value` for `seconds`. When full, what expired is dropped first, then the oldest."""
        self._kept.pop(key, None)
        if len(self._kept) >= self._most:
            self._drop_expired()
        while len(self._kept) >= self._most:
            del self._kept[next(iter(self._kept))]
        self._kept[key] = (value, time.monotonic() + seconds)

    async def delete(self, key: str) -> None:
        """Forgets the key; nothing happens when there is none."""
        self._kept.pop(key, None)

    async def replace(self, key: str, value: str, seconds: int) -> bool:
        """Keeps `value` for `seconds` only if the key holds a value that has not expired, and says whether it did. It
        does not wait between the two, so nothing else in this process comes between them."""
        _, until = self._kept.pop(key, (None, 0.0))
        if time.monotonic() >= until:
            return False
        self._kept[key] = (value, time.monotonic() + seconds)
        return True

    def _drop_expired(self) -> None:
        now = time.monotonic()
        for key in [key for key, (_, until) in self._kept.items() if now >= until]:
            del self._kept[key]
