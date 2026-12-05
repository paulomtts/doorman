from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.modules.access.application.controller import AccessController
from app.modules.access.contract import (
    MOST_CHANGES,
    AddRoles,
    Invite,
    Invited,
    InvitedEach,
    InviteEach,
    ListMembers,
    MembersListed,
    RemoveMembers,
    RemoveRoles,
    UserId,
)
from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import Admitted
from app.web.dependencies import (
    access_controller,
    apps_controller,
    calling_app,
    listing_app,
    per_change,
)
from app.web.responses import done, refuse

router = APIRouter()

Address = Annotated[str, Field(max_length=254)]
Role = Annotated[str, Field(max_length=255)]


class InvitationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: Address | Annotated[list[Address], Field(max_length=MOST_CHANGES)]
    roles: list[Role] = Field(default_factory=list, max_length=30)


class RolesBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    roles: list[Role] = Field(max_length=MOST_CHANGES)


class PeopleBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_ids: list[UUID] = Field(max_length=MOST_CHANGES)


@router.post("/invitations")
def invite(
    body: InvitationBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> dict[str, str | dict[str, str]]:
    """Limited per address and per day too, as the access module counts them, so one app cannot flood a mailbox.

    `email` is one address, answered `{"user_id": ...}`, or a list of up to 100, answered `{"user_ids": {email: ...}}`,
    each invited as alone, with the same limits counted for each address, and each address given counted as one change."""
    if isinstance(body.email, list):
        per_change(request, apps, caller.app, len(dict.fromkeys(body.email)))
        match access.invite_each(InviteEach(caller.app, tuple(body.email), tuple(body.roles), caller.issued_at)):
            case InvitedEach(users):
                return {"user_ids": dict(users)}
            case failure:
                refuse(failure)
    match access.invite(Invite(caller.app, body.email, tuple(body.roles), caller.issued_at)):
        case Invited(user):
            return {"user_id": user}
        case failure:
            refuse(failure)


@router.post("/users/{user_id}/roles/add", status_code=204)
def add_roles(
    user_id: UUID,
    body: RolesBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Up to 100 roles at once, given to one member as the single route gives each, in one change to the identity
    system; a failure of that change says that some changes may have been made."""
    roles = tuple(dict.fromkeys(body.roles))
    per_change(request, apps, caller.app, len(roles))
    return done(access.add_roles_each(AddRoles(caller.app, UserId(str(user_id)), roles, caller.issued_at)))


@router.post("/users/{user_id}/roles/remove", status_code=204)
def remove_roles(
    user_id: UUID,
    body: RolesBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Up to 100 roles at once, taken from one person as the single route takes each; `member` among them removes the
    person from the app."""
    roles = tuple(dict.fromkeys(body.roles))
    per_change(request, apps, caller.app, len(roles))
    return done(access.remove_roles_each(RemoveRoles(caller.app, UserId(str(user_id)), roles, caller.issued_at)))


@router.post("/members/remove", status_code=204)
def remove_members(
    body: PeopleBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Up to 100 people at once, each removed from the app as removing their `member` role removes them."""
    users = tuple(dict.fromkeys(UserId(str(user)) for user in body.user_ids))
    per_change(request, apps, caller.app, len(users))
    return done(access.remove_members(RemoveMembers(caller.app, users, caller.issued_at)))


@router.put("/users/{user_id}/roles/{role}", status_code=204)
def add_role(
    user_id: UUID, role: str, caller: Admitted = Depends(calling_app), access: AccessController = Depends(access_controller)
) -> Response:
    return done(access.add_roles(AddRoles(caller.app, UserId(str(user_id)), (role,), caller.issued_at)))


@router.delete("/users/{user_id}/roles/{role}", status_code=204)
def remove_role(
    user_id: UUID, role: str, caller: Admitted = Depends(calling_app), access: AccessController = Depends(access_controller)
) -> Response:
    return done(access.remove_roles(RemoveRoles(caller.app, UserId(str(user_id)), (role,), caller.issued_at)))


@router.get("/members")
def list_members(app: str = Depends(listing_app), access: AccessController = Depends(access_controller)) -> dict[str, list[dict]]:
    """Everyone holding one of the app's roles, whether or not they hold `member`, in one unpaginated answer. It is a
    snapshot read in pages from the identity system: a person removed while it is read can shift a page, so another
    person may be left out of that listing."""
    match access.list_members(ListMembers(app)):
        case MembersListed(members):
            return {"members": [{"user_id": m.user_id, "email": m.email, "roles": list(m.roles)} for m in members]}
        case failure:
            refuse(failure)
