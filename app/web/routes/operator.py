from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException

from app.modules.apps.application.controller import AppsController
from app.modules.apps.contract import AppId, IssueToken, Missing, Renewed, RenewSecret, SetEnabled, Switched, Unreachable
from app.web.dependencies import apps_controller, operator

router = APIRouter(dependencies=[Depends(operator)])


@router.post("/registration-tokens", status_code=201)
def issue_token(apps: AppsController = Depends(apps_controller)) -> dict[str, str | datetime]:
    issued = apps.issue_token(IssueToken())
    return {"token": issued.token, "expires_at": issued.expires_at}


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
