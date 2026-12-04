from app.kernel.time import Clock
from app.modules.apps.application.ports.app_repo import AppRepo
from app.modules.apps.application.ports.rate_limiter import RateLimiter
from app.modules.apps.application.ports.token_verifier import Caller, TokenVerifier
from app.modules.apps.domain.errors import CallerRefused, TooManyRequests
from app.modules.apps.domain.values import AppId

OPERATOR_ROLE = "doorman-admin"
WINDOW_SECONDS = 60


class GateService:
    """Who is calling, and how often."""

    def __init__(self, apps: AppRepo, verifier: TokenVerifier, limiter: RateLimiter, clock: Clock, operator_client: str):
        self._apps, self._verifier, self._limiter = apps, verifier, limiter
        self._clock, self._operator_client = clock, operator_client

    def authenticate(self, token: str) -> AppId:
        caller = self._verify(token)
        app = self._apps.get(AppId(caller.client_id))
        if app is None:
            raise CallerRefused()
        app.admit(caller.subject)
        return app.id

    def authenticate_operator(self, token: str) -> None:
        caller = self._verify(token)
        if caller.client_id != self._operator_client or OPERATOR_ROLE not in caller.realm_roles:
            raise CallerRefused()

    def throttle(self, key: str, limit: int) -> None:
        window = int(self._clock.now().timestamp()) // WINDOW_SECONDS
        if self._limiter.hit(key, window) > limit:
            raise TooManyRequests()

    def _verify(self, token: str) -> Caller:
        caller = self._verifier.verify(token)
        if caller is None:
            raise CallerRefused()
        return caller
