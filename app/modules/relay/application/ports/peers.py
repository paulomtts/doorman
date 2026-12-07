from typing import Protocol

from app.modules.relay.domain.peer import Peer


class Peers(Protocol):
    def get(self, name: str) -> Peer | None:
        """The app of this name as it is now, or None when there is none. Raises Unavailable when it cannot be read."""
        ...
