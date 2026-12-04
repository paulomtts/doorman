from typing import Protocol


class RateLimiter(Protocol):
    def hit(self, key: str, window: int) -> int:
        """Records one request and returns how many this key has made in this window."""
        ...
