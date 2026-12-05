from typing import Protocol

from app.modules.logs.domain.sender import Sender


class Senders(Protocol):
    def get(self, app: str) -> Sender | None:
        """The app as it stands now: whether it is disabled, and its cut-off."""
        ...
