from typing import Protocol

from app.modules.access.domain.errors import TooManyInvitations
from app.modules.apps.contract import GiveBack, GiveBackResult, Limited, Passed, Throttle, ThrottleResult


class _Throttles(Protocol):
    def throttle(self, command: Throttle) -> ThrottleResult: ...

    def give_back(self, command: GiveBack) -> GiveBackResult: ...


class AppsQuotas:
    """Counted where every other limit is."""

    def __init__(self, apps: _Throttles):
        self._apps = apps

    def count(self, key: str, allowed: int, seconds: int) -> None:
        match self._apps.throttle(Throttle(key, allowed, seconds)):
            case Limited(retry_after):
                raise TooManyInvitations(retry_after)

    def take(self, key: str, allowed: int, seconds: int) -> int:
        match self._apps.throttle(Throttle(key, allowed, seconds, counts_refused=False)):
            case Limited(retry_after):
                raise TooManyInvitations(retry_after)
            case Passed(window):
                return window

    def give_back(self, key: str, window: int) -> None:
        self._apps.give_back(GiveBack(key, window))
