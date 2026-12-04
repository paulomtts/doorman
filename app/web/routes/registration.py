from dataclasses import fields

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import (
    AppId,
    Definition,
    InUse,
    Invalid,
    Missing,
    Register,
    Registered,
    Taken,
    TokenInvalid,
    Unreachable,
    Update,
    Updated,
)
from app.web.dependencies import apps_controller, calling_app, entry_limit, token_of

router = APIRouter()


async def known_fields_only(request: Request) -> None:
    """A misspelled field, such as `role`, would otherwise register an app without any roles."""
    try:
        body = await request.json()
    except ValueError:
        return
    unknown = sorted(set(body) - {field.name for field in fields(Definition)}) if isinstance(body, dict) else []
    if unknown:
        raise HTTPException(422, f"Unknown fields: {', '.join(unknown)}.")


@router.post("/apps", status_code=201, dependencies=[Depends(entry_limit)])
def register(
    body: Definition,
    token: str = Depends(token_of),
    known: None = Depends(known_fields_only),
    apps: AppsController = Depends(apps_controller),
) -> dict[str, str]:
    """The bearer token here is the one-time registration token."""
    match apps.register(Register(token, body)):
        case Registered(app, secret):
            return {"client_id": app, "client_secret": secret}
        case TokenInvalid():
            raise HTTPException(401, "The registration token is not valid.")
        case Invalid(reason):
            raise HTTPException(422, reason)
        case Taken():
            raise HTTPException(409, "That app name is already taken.")
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


@router.put("/apps/self", status_code=204)
def update(
    body: Definition,
    app: AppId = Depends(calling_app),
    known: None = Depends(known_fields_only),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    match apps.update(Update(app, body)):
        case Updated():
            return Response(status_code=204)
        case Missing():
            raise HTTPException(404, "The app does not exist.")
        case Invalid(reason):
            raise HTTPException(422, reason)
        case InUse(reason):
            raise HTTPException(409, reason)
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")
