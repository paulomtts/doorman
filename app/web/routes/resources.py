from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from app.modules.access.application.controller import AccessController
from app.modules.access.contract import (
    Allowed,
    Check,
    DeleteResource,
    Denied,
    GrantRole,
    RegisterResource,
    Resource,
    RevokeRole,
    UserId,
)
from app.web.dependencies import access_controller, calling_app
from app.web.responses import done, refuse

router = APIRouter()


class CheckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID
    permission: str = Field(max_length=61)
    resource_type: str = Field(max_length=30)
    resource_id: str = Field(max_length=128)


@router.put("/resources/{kind}/{resource_id}", status_code=204)
def register(
    kind: str, resource_id: str, app: str = Depends(calling_app), access: AccessController = Depends(access_controller)
) -> Response:
    return done(access.register_resource(RegisterResource(app, Resource(kind, resource_id))))


@router.delete("/resources/{kind}/{resource_id}", status_code=204)
def delete(kind: str, resource_id: str, app: str = Depends(calling_app), access: AccessController = Depends(access_controller)) -> Response:
    return done(access.delete_resource(DeleteResource(app, Resource(kind, resource_id))))


@router.put("/resources/{kind}/{resource_id}/grants/{user_id}/{role}", status_code=204)
def grant(
    kind: str,
    resource_id: str,
    user_id: UUID,
    role: str,
    app: str = Depends(calling_app),
    access: AccessController = Depends(access_controller),
) -> Response:
    return done(access.grant(GrantRole(app, Resource(kind, resource_id), UserId(str(user_id)), role)))


@router.delete("/resources/{kind}/{resource_id}/grants/{user_id}/{role}", status_code=204)
def revoke(
    kind: str,
    resource_id: str,
    user_id: UUID,
    role: str,
    app: str = Depends(calling_app),
    access: AccessController = Depends(access_controller),
) -> Response:
    return done(access.revoke(RevokeRole(app, Resource(kind, resource_id), UserId(str(user_id)), role)))


@router.post("/check")
def check(body: CheckBody, app: str = Depends(calling_app), access: AccessController = Depends(access_controller)) -> dict[str, bool]:
    command = Check(app, UserId(str(body.user_id)), body.permission, Resource(body.resource_type, body.resource_id))
    match access.check(command):
        case Allowed():
            return {"allowed": True}
        case Denied():
            return {"allowed": False}
        case failure:
            refuse(failure)
