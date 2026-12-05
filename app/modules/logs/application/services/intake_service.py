from app.kernel.time import Clock
from app.modules.logs.application.ports.batch_reader import BatchReader
from app.modules.logs.application.ports.data_quota import DataQuota
from app.modules.logs.application.ports.log_store import LogStore
from app.modules.logs.application.ports.senders import Senders
from app.modules.logs.domain.batch import MOST_DATA_A_MINUTE, NS
from app.modules.logs.domain.errors import SenderRefused


class IntakeService:
    """Log lines an app sends from its own machines, stored under its name."""

    def __init__(self, reader: BatchReader, store: LogStore, clock: Clock, senders: Senders, quota: DataQuota):
        self._reader, self._store, self._clock = reader, store, clock
        self._senders, self._quota = senders, quota

    def push(self, app: str, body: bytes, issued_at: int) -> int:
        """Each app may store `MOST_DATA_A_MINUTE` bytes a minute; a batch past it is refused whole, uncounted, until
        the minute ends. The app is looked at again just before the lines are stored, so a disable or a cut-off that
        lands while the body arrives or is read stops them; one that lands during the call to the store does not."""
        clock = self._clock.now()
        now = int(clock.timestamp()) * NS + clock.microsecond * 1000
        records = self._reader.read(body, now).records(now)
        if records:
            self._quota.take(app, sum(record.size for record in records), MOST_DATA_A_MINUTE)
            sender = self._senders.get(app)
            if sender is None:
                raise SenderRefused()
            sender.require_current(issued_at)
            self._store.write(app, records)
        return len(records)
