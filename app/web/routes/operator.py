from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import (
    AppId,
    Invalid,
    Issued,
    IssueToken,
    Missing,
    Renewed,
    RenewSecret,
    SetEnabled,
    Switched,
    Taken,
    Unreachable,
)
from app.web.dependencies import apps_controller, operator

router = APIRouter(dependencies=[Depends(operator)])


class TokenBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(max_length=40)


@router.post("/registration-tokens", status_code=201)
def issue_token(body: TokenBody, apps: AppsController = Depends(apps_controller)) -> dict[str, str | datetime]:
    """The token registers only the app name given here."""
    match apps.issue_token(IssueToken(body.name)):
        case Issued(token, expires_at):
            return {"token": token, "expires_at": expires_at}
        case Invalid(reason):
            raise HTTPException(422, reason)
        case Taken(reason):
            raise HTTPException(409, reason)


@router.post("/apps/{app_id}/disable")
def disable(app_id: str, apps: AppsController = Depends(apps_controller)) -> dict[str, bool]:
    return _switch(apps, app_id, False)


@router.post("/apps/{app_id}/enable")
def enable(app_id: str, apps: AppsController = Depends(apps_controller)) -> dict[str, bool]:
    return _switch(apps, app_id, True)


@router.post("/apps/{app_id}/secret")
def renew_secret(app_id: str, apps: AppsController = Depends(apps_controller)) -> dict[str, str]:
    match apps.renew_secret(RenewSecret(AppId(app_id))):
        case Renewed(secret):
            return {"client_secret": secret}
        case Missing():
            raise HTTPException(404, "The app does not exist.")
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


def _switch(apps: AppsController, app_id: str, enabled: bool) -> dict[str, bool]:
    match apps.set_enabled(SetEnabled(AppId(app_id), enabled)):
        case Switched(now_enabled):
            return {"enabled": now_enabled}
        case Missing():
            raise HTTPException(404, "The app does not exist.")
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")
