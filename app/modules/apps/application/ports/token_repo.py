from datetime import datetime
from typing import Protocol


class TokenRepo(Protocol):
    """One-time registration tokens, known only by their digest."""

    def add(self, digest: str, expires_at: datetime) -> None: ...
    def claim(self, digest: str, now: datetime) -> bool:
        """Marks an unused, unexpired token as used. Two claims of one token cannot both succeed."""
        ...

    def release(self, digest: str) -> None: ...
