from app.kernel.time import Clock
from app.modules.apps.application.ports.app_repo import AppRepo
from app.modules.apps.application.ports.rate_limiter import RateLimiter
from app.modules.apps.application.ports.token_verifier import Caller, TokenVerifier
from app.modules.apps.domain.errors import CallerRefused, TooManyRequests
from app.modules.apps.domain.values import AppId

OPERATOR_ROLE = "doorman-admin"


class GateService:
    """Who is calling, and how often."""

    def __init__(self, apps: AppRepo, verifier: TokenVerifier, limiter: RateLimiter, clock: Clock, operator_client: str):
        self._apps, self._verifier, self._limiter = apps, verifier, limiter
        self._clock, self._operator_client = clock, operator_client

    def authenticate(self, token: str) -> tuple[AppId, int]:
        """The app, and when its token was issued."""
        caller = self._verify(token)
        app = self._apps.get(AppId(caller.client_id))
        if app is None:
            raise CallerRefused()
        app.admit(caller.subject, caller.issued_at)
        return app.id, caller.issued_at

    def authenticate_operator(self, token: str) -> None:
        caller = self._verify(token)
        if caller.client_id != self._operator_client or OPERATOR_ROLE not in caller.realm_roles:
            raise CallerRefused()

    def throttle(self, key: str, limit: int, seconds: int, amount: int, counts_refused: bool) -> int:
        """Windows are fixed: a minute's starts on the minute, a day's at midnight UTC. The amount is added and the total
        read in one step, so concurrent requests cannot pass the limit together; without `counts_refused`, a refused
        amount is given back at once. Returns the window's start, to give the amount back in if what it counted fails."""
        now = int(self._clock.now().timestamp())
        start = now - now % seconds
        if self._limiter.hit(key, start, amount) > limit:
            if not counts_refused:
                self._limiter.hit(key, start, -amount)
            raise TooManyRequests(start + seconds - now)
        return start

    def give_back(self, key: str, window: int) -> None:
        self._limiter.hit(key, window, -1)

    def _verify(self, token: str) -> Caller:
        caller = self._verifier.verify(token)
        if caller is None:
            raise CallerRefused()
        return caller
