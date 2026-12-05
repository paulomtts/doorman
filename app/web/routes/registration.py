from dataclasses import asdict, fields

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import (
    Admitted,
    Branding,
    Definition,
    DefinitionRead,
    InUse,
    Invalid,
    Missing,
    ReadDefinition,
    Refused,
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
    if not isinstance(body, dict):
        return
    unknown = sorted(set(body) - {field.name for field in fields(Definition)})
    branding = body.get("branding")
    if isinstance(branding, dict):
        unknown += sorted(f"branding.{name}" for name in set(branding) - {field.name for field in fields(Branding)})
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
            raise HTTPException(401, "The registration token is invalid, used, expired, or issued for another name.")
        case Invalid(reason):
            raise HTTPException(422, reason)
        case Taken(reason):
            raise HTTPException(409, reason)
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


@router.put("/apps/self", status_code=204)
def update(
    body: Definition,
    caller: Admitted = Depends(calling_app),
    known: None = Depends(known_fields_only),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    match apps.update(Update(caller.app, body, caller.issued_at)):
        case Updated():
            return Response(status_code=204)
        case Missing():
            raise HTTPException(404, "The app does not exist.")
        case Invalid(reason):
            raise HTTPException(422, reason)
        case InUse(reason):
            raise HTTPException(409, reason)
        case Refused():
            raise HTTPException(401, "The caller is not a registered, enabled app.")
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


@router.get("/apps/self")
def read(caller: Admitted = Depends(calling_app), apps: AppsController = Depends(apps_controller)) -> dict[str, object]:
    """What the app last registered or updated successfully, in the shape it is sent."""
    match apps.read_definition(ReadDefinition(caller.app, caller.issued_at)):
        case DefinitionRead(definition):
            return {
                "name": definition.name,
                "redirect_uris": list(definition.redirect_uris),
                "home_url": definition.home_url,
                "resource_types": {kind: list(actions) for kind, actions in definition.resource_types.items()},
                "roles": {role: list(permissions) for role, permissions in definition.roles.items()},
                "branding": asdict(definition.branding) if definition.branding else None,
            }
        case Missing():
            raise HTTPException(404, "The app does not exist.")
        case Refused():
            raise HTTPException(401, "The caller is not a registered, enabled app.")
