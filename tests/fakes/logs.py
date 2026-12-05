from app.modules.logs.domain.errors import BatchInvalid, BatchTooLarge
from app.modules.logs.domain.sender import Sender


class FakeBatchReader:
    """Reads the batches it starts with, by body; a body listed as too large is refused as such, and any other cannot be
    read."""

    def __init__(self, batches=None, too_large=()):
        self.batches, self.too_large = dict(batches or {}), set(too_large)

    def read(self, body, now):
        if body in self.too_large:
            raise BatchTooLarge()
        if body not in self.batches:
            raise BatchInvalid("The batch cannot be read.")
        return self.batches[body]


class FakeSenders:
    """Every app is enabled and never cut off, unless it starts otherwise."""

    def __init__(self, senders=None):
        self.senders = dict(senders or {})

    def get(self, app):
        return self.senders.get(app, Sender(False, None))
