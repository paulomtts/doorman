from typing import Protocol


class DataQuota(Protocol):
    def take(self, app: str, size: int, most: int) -> None:
        """Counts `size` bytes against what the app may store this minute. Raises DataLimited, counting nothing, when
        that would pass `most`."""
        ...
