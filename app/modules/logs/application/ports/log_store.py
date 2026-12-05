from typing import Protocol

from app.modules.logs.domain.batch import Record


class LogStore(Protocol):
    def write(self, app: str, records: tuple[Record, ...]) -> None:
        """Stores the lines under the app's name. Raises BatchInvalid when the store refuses them for good, so sending them
        again would not help, and Unavailable when it does not take them for now."""
        ...
