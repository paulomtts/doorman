from datetime import UTC, datetime


class FakeClock:
    def __init__(self, now: datetime = datetime(2026, 1, 1, tzinfo=UTC)):
        self._now = now

    def now(self) -> datetime:
        return self._now
