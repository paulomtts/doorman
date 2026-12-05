from typing import Protocol


class RateLimiter(Protocol):
    def hit(self, key: str, window: int, amount: int = 1) -> int:
        """Adds `amount` to the key's count in this window, named by its start in epoch seconds, and returns the new
        count; a negative amount gives back what was counted. Windows of up to a day are kept whole."""
        ...
