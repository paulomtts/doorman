from contextlib import AbstractContextManager
from typing import Protocol


class Locks(Protocol):
    def hold(self, key: str) -> AbstractContextManager[None]:
        """While one caller holds a key, every other caller asking for that key waits."""
        ...
