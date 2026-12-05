import asyncio
from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from app.modules.apps.contract import Admitted
from app.modules.logs.application.controller import LogsController
from app.modules.logs.contract import Invalid, Limited, PushLogs, Refused, Stored, TooLarge, Unreachable
from app.web.dependencies import logging_app, logs_controller

MOST_BODY = 2 * 1024 * 1024
"""As sent, still compressed; the module limits it again once unpacked."""
TOO_LARGE = "The batch is too large."
READING = 10.0
"""Seconds a body may take to arrive, so a slow sender cannot hold a place."""

router = APIRouter()


class InFlight:
    """Places for pushes: a push holds one from before its body is read until the store answers, at most `most` in all
    and `per_app` for any one app, so a few pushes waiting on the store cannot take the threads checks and changes need,
    and one app cannot take every place."""

    def __init__(self, most: int, per_app: int):
        self.most, self.per_app, self.apps = most, per_app, Counter[str]()

    def take(self, app: str) -> bool:
        if self.apps.total() >= self.most or self.apps[app] >= self.per_app:
            return False
        self.apps[app] += 1
        return True

    def free(self, app: str) -> None:
        self.apps[app] -= 1
        if not self.apps[app]:
            del self.apps[app]


PUSHING = InFlight(8, 2)


@router.post("/logs", status_code=204)
async def push(request: Request, caller: Admitted = Depends(logging_app), logs: LogsController = Depends(logs_controller)) -> Response:
    """Lines from an app's own Alloy (`loki.write`), stored under the app its token names. The token is checked and
    counted, and a place taken (`PUSHING`), before the body is read; the body must arrive within `READING` seconds, and
    the place is held until the store answers, which is bounded only by the Loki client's timeout (10 s without
    progress at each step). The app is looked at again just before its lines are stored (`Refused`)."""
    app, kind = caller.app, request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if kind != "application/x-protobuf" or request.headers.get("content-encoding", "snappy").lower() != "snappy":
        raise HTTPException(415, "Send Loki's push protocol as Alloy does: snappy-compressed protobuf.")
    if not PUSHING.take(app):
        raise HTTPException(503, "Too many log pushes at once.", {"Retry-After": "1"})
    try:
        try:
            async with asyncio.timeout(READING):
                body = await _body(request)
        except TimeoutError:
            raise HTTPException(408, "The batch took too long to send.") from None
        result = await run_in_threadpool(logs.push, PushLogs(app, body, caller.issued_at))
    finally:
        PUSHING.free(app)
    match result:
        case Stored():
            return Response(status_code=204)
        case Invalid(reason):
            raise HTTPException(400, reason)
        case TooLarge():
            raise HTTPException(413, TOO_LARGE)
        case Limited(retry_after):
            raise HTTPException(429, "Too many log lines this minute.", {"Retry-After": str(retry_after)})
        case Refused():
            raise HTTPException(401, "The caller is not a registered, enabled app.")
        case Unreachable():
            raise HTTPException(503, "A dependency is unavailable.")


async def _body(request: Request) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MOST_BODY:
        raise HTTPException(413, TOO_LARGE)
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MOST_BODY:
            raise HTTPException(413, TOO_LARGE)
    return bytes(body)
