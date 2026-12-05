from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from app.modules.access.application.controller import AccessController
from app.modules.access.contract import (
    MOST_CHANGES,
    Allowed,
    AllowedListed,
    Check,
    CheckEach,
    CheckedEach,
    DeleteResource,
    DeleteResources,
    Denied,
    GrantRole,
    GrantRoles,
    GrantsListed,
    ListAllowed,
    ListGrants,
    RegisterResource,
    RegisterResources,
    Resource,
    RevokeRole,
    RevokeRoles,
    UserId,
)
from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import Admitted
from app.web.dependencies import access_controller, apps_controller, calling_app, checking_app, listing_app, per_change
from app.web.responses import done, refuse

router = APIRouter()


Permission = Annotated[str, Field(max_length=61)]


class CheckBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID
    permission: Permission | Annotated[list[Permission], Field(min_length=1)]
    resource_type: str = Field(max_length=30)
    resource_id: str = Field(max_length=128)


ItemId = Annotated[str, Field(max_length=128)]
Role = Annotated[str, Field(max_length=255)]


class ItemsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ids: list[ItemId] = Field(max_length=MOST_CHANGES)


class OwnedItemsBody(ItemsBody):
    owner: UUID | None = None
    """With `role`, the person granted that role on every item."""
    role: Role | None = None


class GrantsBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_ids: list[UUID] = Field(max_length=MOST_CHANGES)
    roles: list[Role] = Field(max_length=MOST_CHANGES)


class ListAllowedBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID
    permission: str = Field(max_length=61)
    resource_type: str = Field(max_length=30)
    after: str | None = Field(default=None, max_length=128)
    limit: int = 100


@router.put("/resources/{kind}/{resource_id}", status_code=204)
def register(
    kind: str, resource_id: str, caller: Admitted = Depends(calling_app), access: AccessController = Depends(access_controller)
) -> Response:
    return done(access.register_resource(RegisterResource(caller.app, Resource(kind, resource_id), caller.issued_at)))


@router.delete("/resources/{kind}/{resource_id}", status_code=204)
def delete(
    kind: str, resource_id: str, caller: Admitted = Depends(calling_app), access: AccessController = Depends(access_controller)
) -> Response:
    return done(access.delete_resource(DeleteResource(caller.app, Resource(kind, resource_id), caller.issued_at)))


@router.post("/resources/{kind}/register", status_code=204)
def register_each(
    kind: str,
    body: OwnedItemsBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Up to 100 items of one type, each registered as alone; with `owner` and `role`, that person is also granted the
    role on each. Every item and the owner are checked first: one that would be refused refuses them all. An item
    already registered goes to the owner only if nobody holds a role on it or the owner already holds that role; any
    other answers 409 and nothing changes."""
    if (body.owner is None) != (body.role is None):
        raise HTTPException(422, "Give an owner and a role together, or neither.")
    ids = tuple(dict.fromkeys(body.ids))
    per_change(request, apps, caller.app, len(ids))
    owner = UserId(str(body.owner)) if body.owner is not None else None
    return done(access.register_resources(RegisterResources(caller.app, kind, ids, owner, body.role, caller.issued_at)))


@router.post("/resources/{kind}/delete", status_code=204)
def delete_each(
    kind: str,
    body: ItemsBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Up to 100 items of one type, each deleted as alone with every grant on it: all of them, or on a failure none."""
    ids = tuple(dict.fromkeys(body.ids))
    per_change(request, apps, caller.app, len(ids))
    return done(access.delete_resources(DeleteResources(caller.app, kind, ids, caller.issued_at)))


@router.post("/resources/{kind}/{resource_id}/grant", status_code=204)
def grant_each(
    kind: str,
    resource_id: str,
    body: GrantsBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Every role to every person on one item, each as the single grant gives it: at most 100 people times roles."""
    users, roles = _people_and_roles(body)
    per_change(request, apps, caller.app, len(users) * len(roles))
    command = GrantRoles(caller.app, Resource(kind, resource_id), users, roles, caller.issued_at)
    return done(access.grant_roles(command))


@router.post("/resources/{kind}/{resource_id}/revoke", status_code=204)
def revoke_each(
    kind: str,
    resource_id: str,
    body: GrantsBody,
    request: Request,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
    apps: AppsController = Depends(apps_controller),
) -> Response:
    """Every role from every person on one item, each as the single revocation takes it: at most 100 people times
    roles."""
    users, roles = _people_and_roles(body)
    per_change(request, apps, caller.app, len(users) * len(roles))
    command = RevokeRoles(caller.app, Resource(kind, resource_id), users, roles, caller.issued_at)
    return done(access.revoke_roles(command))


def _people_and_roles(body: GrantsBody) -> tuple[tuple[UserId, ...], tuple[str, ...]]:
    return tuple(dict.fromkeys(UserId(str(user)) for user in body.user_ids)), tuple(dict.fromkeys(body.roles))


@router.put("/resources/{kind}/{resource_id}/grants/{user_id}/{role}", status_code=204)
def grant(
    kind: str,
    resource_id: str,
    user_id: UUID,
    role: str,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
) -> Response:
    return done(access.grant(GrantRole(caller.app, Resource(kind, resource_id), UserId(str(user_id)), role, caller.issued_at)))


@router.delete("/resources/{kind}/{resource_id}/grants/{user_id}/{role}", status_code=204)
def revoke(
    kind: str,
    resource_id: str,
    user_id: UUID,
    role: str,
    caller: Admitted = Depends(calling_app),
    access: AccessController = Depends(access_controller),
) -> Response:
    return done(access.revoke(RevokeRole(caller.app, Resource(kind, resource_id), UserId(str(user_id)), role, caller.issued_at)))


@router.post("/check")
def check(
    body: CheckBody, app: str = Depends(checking_app), access: AccessController = Depends(access_controller)
) -> dict[str, bool | dict[str, bool]]:
    """`permission` is one permission, answered `{"allowed": bool}`, or a list of the item's type, answered
    `{"allowed": {permission: bool}}`, each as a check of that one would answer it; the access module refuses a list of
    more than `MOST_PERMISSIONS` once duplicates count once. Counted as one check either way."""
    user, resource = UserId(str(body.user_id)), Resource(body.resource_type, body.resource_id)
    if isinstance(body.permission, list):
        match access.check_each(CheckEach(app, user, tuple(body.permission), resource)):
            case CheckedEach(answers):
                return {"allowed": dict(answers)}
            case failure:
                refuse(failure)
    match access.check(Check(app, user, body.permission, resource)):
        case Allowed():
            return {"allowed": True}
        case Denied():
            return {"allowed": False}
        case failure:
            refuse(failure)


@router.post("/check/list")
def list_allowed(
    body: ListAllowedBody, app: str = Depends(checking_app), access: AccessController = Depends(access_controller)
) -> dict[str, list[str] | str | None]:
    """The app's registered items of one type on which the person has the permission, exactly as checks would answer
    each, a page at a time. Counted with checks: a page costs a bounded amount of work."""
    command = ListAllowed(app, UserId(str(body.user_id)), body.permission, body.resource_type, body.after, body.limit)
    match access.list_allowed(command):
        case AllowedListed(ids, following):
            return {"resource_ids": list(ids), "next": following}
        case failure:
            refuse(failure)


@router.get("/grants")
def list_grants(app: str = Depends(listing_app), access: AccessController = Depends(access_controller)) -> dict[str, list[dict]]:
    """Every grant of the app's, in one unpaginated answer read at once: a snapshot of the moment it was read."""
    match access.list_grants(ListGrants(app)):
        case GrantsListed(grants):
            rows = [{"resource_type": g.resource_type, "resource_id": g.resource_id, "user_id": g.user_id, "role": g.role} for g in grants]
            return {"grants": rows}
        case failure:
            refuse(failure)
