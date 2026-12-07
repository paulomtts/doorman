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
    GiveBack,
    Limited,
    Passed,
    Refused,
    Throttle,
    Unreachable,
)
from app.modules.credits.application.controller import CreditsController
from app.modules.logs.application.controller import LogsController
from app.modules.relay.application.controller import RelayController

PER_ADDRESS = 1200
PER_APP = 600
PER_ADDRESS_ENTRY = 10
LOGS_PER_ADDRESS = 600
LOGS_PER_APP = 300
LISTINGS_PER_APP = 10
CREDITS_PER_APP, CREDITS_PER_ADDRESS = 6000, 12000

bearer = HTTPBearer(auto_error=False)


def apps_controller(request: Request) -> AppsController:
    return request.app.state.apps


def access_controller(request: Request) -> AccessController:
    return request.app.state.access


def logs_controller(request: Request) -> LogsController:
    return request.app.state.logs


def credits_controller(request: Request) -> CreditsController:
    return request.app.state.credits


def relay_controller(request: Request) -> RelayController:
    return request.app.state.relay


def token_of(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if credentials is None:
        raise HTTPException(401, "A bearer token is required.")
    return credentials.credentials


def limit(apps: AppsController, key: str, allowed: int, seconds: int = 60) -> None:
    match apps.throttle(Throttle(key, allowed, seconds)):
        case Limited(retry_after):
            raise HTTPException(429, "Too many requests.", {"Retry-After": str(retry_after)})


def per_change(request: Request, apps: AppsController, app: str, changes: int) -> None:
    """A call with lists counts once for each change it makes, against the same limits as the calls one at a time. A
    call of more changes than one call may make is left for the access module to refuse."""
    if changes <= MOST_CHANGES:
        per_entry(request, apps, app, "", changes, PER_APP, PER_ADDRESS)


def per_entry(request: Request, apps: AppsController, app: str, kind: str, entries: int, per_app: int, per_address: int) -> None:
    """The door counted one, so the rest of a call's entries are counted here, against the app's and the address's
    limits of that kind, before anything is done. Over a limit, the whole call is refused and nothing it would have
    added is kept: a limit that refuses counts nothing, and what the app's limit counted before the address's refused
    is given back, one at a time (at most `MOST_CHANGES` - 1, and only when the address's limit refuses)."""
    extra = entries - 1
    if extra <= 0:
        return
    counted: list[tuple[str, int]] = []
    for key, allowed in ((f"{kind}app:{app}", per_app), (f"{kind}ip:{address_of(request)}", per_address)):
        match apps.throttle(Throttle(key, allowed, 60, extra, counts_refused=False)):
            case Limited(retry_after):
                for held, window in counted:
                    for _ in range(extra):
                        apps.give_back(GiveBack(held, window))
                raise HTTPException(429, "Too many requests.", {"Retry-After": str(retry_after)})
            case Passed(window):
                counted.append((key, window))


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


def crediting_app(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> Admitted:
    """Credit calls are counted apart from every other call, with limits ten times as high: an app may check a balance
    before each action it takes."""
    return _admit(apps, token, address_of(request), "credits-", CREDITS_PER_ADDRESS, CREDITS_PER_APP)


def sending_app(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> Admitted:
    """Sends are counted apart from every other call, so a flood of jobs cannot block checks or changes; each target of
    a send is counted again once it is known (`per_entry`)."""
    return _admit(apps, token, address_of(request), "send-")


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
