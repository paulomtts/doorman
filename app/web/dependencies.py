from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.modules.access.application.controller import AccessController
from app.modules.access.contract import MOST_CHANGES
from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import (
    Admitted,
    Allowed,
    AppId,
    Authenticate,
    AuthenticateOperator,
    Limited,
    Refused,
    Throttle,
    Unreachable,
)
from app.modules.logs.application.controller import LogsController

PER_ADDRESS = 1200
PER_APP = 600
PER_ADDRESS_ENTRY = 10
LOGS_PER_ADDRESS = 600
LOGS_PER_APP = 300
LISTINGS_PER_APP = 10

bearer = HTTPBearer(auto_error=False)


def apps_controller(request: Request) -> AppsController:
    return request.app.state.apps


def access_controller(request: Request) -> AccessController:
    return request.app.state.access


def logs_controller(request: Request) -> LogsController:
    return request.app.state.logs


def token_of(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if credentials is None:
        raise HTTPException(401, "A bearer token is required.")
    return credentials.credentials


def limit(apps: AppsController, key: str, allowed: int, seconds: int = 60) -> None:
    match apps.throttle(Throttle(key, allowed, seconds)):
        case Limited(retry_after):
            raise HTTPException(429, "Too many requests.", {"Retry-After": str(retry_after)})


def per_change(request: Request, apps: AppsController, app: str, changes: int) -> None:
    """A call with lists counts once for each change it makes, against the same limits as the calls one at a time:
    the door counted one, so the rest is counted here, before anything is changed. Over the limit, the whole call is
    refused and what it would have added is not kept. A call of more changes than one call may make is left for the
    access module to refuse."""
    extra = changes - 1
    if extra <= 0 or changes > MOST_CHANGES:
        return
    for key, allowed in ((f"app:{app}", PER_APP), (f"ip:{address_of(request)}", PER_ADDRESS)):
        match apps.throttle(Throttle(key, allowed, 60, extra, counts_refused=False)):
            case Limited(retry_after):
                raise HTTPException(429, "Too many requests.", {"Retry-After": str(retry_after)})


def address_of(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def calling_app(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> Admitted:
    """The address is limited before the token is read, so forged tokens cannot be sent without end. The app comes
    with when its token was issued, so a change is checked against the app's cut-off again when it is written."""
    return _admit(apps, token, address_of(request), "")


def checking_app(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> AppId:
    """Permission checks are counted apart from changes, so a flood of checks cannot block a removal."""
    return _admit(apps, token, address_of(request), "check-").app


def listing_app(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> AppId:
    """Listings read every member or grant at once, so they are counted apart and allowed only a few a minute."""
    return _admit(apps, token, address_of(request), "list-", PER_ADDRESS, LISTINGS_PER_APP).app


def logging_app(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> Admitted:
    """Log pushes are counted apart from checks and changes, so a noisy shipper cannot block either."""
    return _admit(apps, token, address_of(request), "logs-", LOGS_PER_ADDRESS, LOGS_PER_APP)


def _admit(apps: AppsController, token: str, address: str, kind: str, per_address: int = PER_ADDRESS, per_app: int = PER_APP) -> Admitted:
    limit(apps, f"{kind}ip:{address}", per_address)
    match apps.authenticate(Authenticate(token)):
        case Admitted(app) as admitted:
            limit(apps, f"{kind}app:{app}", per_app)
            return admitted
        case Refused():
            raise HTTPException(401, "The caller is not a registered, enabled app.")
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


def operator(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> None:
    limit(apps, f"operator:{address_of(request)}", PER_APP)
    match apps.authenticate_operator(AuthenticateOperator(token)):
        case Allowed():
            return
        case Refused():
            raise HTTPException(403, "The token is invalid or expired, or is not an operator's.")
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


def entry_limit(request: Request, apps: AppsController = Depends(apps_controller)) -> None:
    limit(apps, f"register:{address_of(request)}", PER_ADDRESS_ENTRY)
