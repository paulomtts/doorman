from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.modules.access.application.controller import AccessController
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

PER_ADDRESS = 1200
PER_APP = 600
PER_ADDRESS_ENTRY = 10
PER_INVITED_ADDRESS = 3

bearer = HTTPBearer(auto_error=False)


def apps_controller(request: Request) -> AppsController:
    return request.app.state.apps


def access_controller(request: Request) -> AccessController:
    return request.app.state.access


def token_of(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> str:
    if credentials is None:
        raise HTTPException(401, "A bearer token is required.")
    return credentials.credentials


def limit(apps: AppsController, key: str, allowed: int) -> None:
    match apps.throttle(Throttle(key, allowed)):
        case Limited():
            raise HTTPException(429, "Too many requests.", {"Retry-After": "60"})


def address_of(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def calling_app(request: Request, token: str = Depends(token_of), apps: AppsController = Depends(apps_controller)) -> AppId:
    """The address is limited before the token is read, so forged tokens cannot be sent without end."""
    limit(apps, f"ip:{address_of(request)}", PER_ADDRESS)
    match apps.authenticate(Authenticate(token)):
        case Admitted(app):
            limit(apps, f"app:{app}", PER_APP)
            return app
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
