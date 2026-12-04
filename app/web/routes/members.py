from hashlib import sha256
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field

from app.modules.access.application.controller import AccessController
from app.modules.access.contract import AddRoles, Invite, Invited, RemoveRoles, UserId
from app.modules.apps.application.controller import AppsController
from app.web.dependencies import PER_INVITED_ADDRESS, access_controller, apps_controller, calling_app, limit
from app.web.responses import done, refuse

router = APIRouter()


class InvitationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=254)
    roles: list[str] = Field(default_factory=list, max_length=30)


def invitation_key(app: str, email: str) -> str:
    """The address is stored only as a digest, and any text a request can carry makes a valid key."""
    return f"invite:{app}:{sha256(email.lower().encode(errors='surrogatepass')).hexdigest()[:32]}"


@router.post("/invitations")
def invite(
    body: InvitationBody,
    app: str = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict[str, str]:
    """Limited per address too, so one app cannot flood a mailbox. Each app has its own count: none can block another."""
    limit(apps, invitation_key(app, body.email), PER_INVITED_ADDRESS)
    match access.invite(Invite(app, body.email, tuple(body.roles))):
        case Invited(user):
            return {"user_id": user}
        case failure:
            refuse(failure)


@router.put("/users/{user_id}/roles/{role}", status_code=204)
def add_role(user_id: UUID, role: str, app: str = Depends(calling_app), access: AccessController = Depends(access_controller)) -> Response:
    return done(access.add_roles(AddRoles(app, UserId(str(user_id)), (role,))))


@router.delete("/users/{user_id}/roles/{role}", status_code=204)
def remove_role(
    user_id: UUID, role: str, app: str = Depends(calling_app), access: AccessController = Depends(access_controller)
) -> Response:
    return done(access.remove_roles(RemoveRoles(app, UserId(str(user_id)), (role,))))
