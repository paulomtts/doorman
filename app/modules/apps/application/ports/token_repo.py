from datetime import datetime
from typing import Protocol


class TokenRepo(Protocol):
    """One-time registration tokens, known only by their digest."""

    def add(self, digest: str, name: str, expires_at: datetime) -> None: ...
    def claim(self, digest: str, name: str, now: datetime) -> bool:
        """Marks an unused, unexpired token issued for this name as used. Two claims of one token cannot both succeed."""
        ...

    def release(self, digest: str) -> None: ...
