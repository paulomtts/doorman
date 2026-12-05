from typing import Protocol

from app.modules.logs.domain.batch import Batch


class BatchReader(Protocol):
    def read(self, body: bytes, now: int) -> Batch:
        """The batch a log shipper sent, as it sent it. Raises BatchTooLarge when it unpacks to more than the domain's
        limits, and BatchInvalid when it cannot be read or, as it is read, a line breaks a rule of `Entry.check` at
        `now` (nanoseconds)."""
        ...
