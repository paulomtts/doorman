from typing import Protocol

from app.modules.apps.contract import Limited, Throttle, ThrottleResult
from app.modules.logs.domain.errors import DataLimited

MINUTE = 60


class _Throttles(Protocol):
    def throttle(self, command: Throttle) -> ThrottleResult: ...


class AppsDataQuota:
    """Counted where every other limit is: a window a minute long, per app, one statement for each push."""

    def __init__(self, apps: _Throttles):
        self._apps = apps

    def take(self, app: str, size: int, most: int) -> None:
        match self._apps.throttle(Throttle(f"logs-data:{app}", most, MINUTE, amount=size, counts_refused=False)):
            case Limited(retry_after):
                raise DataLimited(retry_after)
