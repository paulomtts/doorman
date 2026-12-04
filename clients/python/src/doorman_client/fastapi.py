from collections.abc import Awaitable, Callable

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from doorman_client.client import Doorman, NoAccess, Principal, Unauthenticated

bearer = HTTPBearer(auto_error=False)


def signed_in(doorman: Doorman) -> Callable[..., Awaitable[Principal]]:
    """A dependency that gives the route its verified user: `user: Principal = Depends(signed_in(doorman))`."""

    async def principal(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)) -> Principal:
        if credentials is None:
            raise HTTPException(401, "A bearer token is required.", {"WWW-Authenticate": "Bearer"})
        try:
            return await doorman.verify(credentials.credentials)
        except Unauthenticated as error:
            raise HTTPException(401, str(error), {"WWW-Authenticate": "Bearer"}) from error
        except NoAccess as error:
            raise HTTPException(403, str(error)) from error

    return principal
