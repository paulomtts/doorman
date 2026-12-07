"""Notes on doorman: people sign in, write notes and share them by email. See README.md to run it."""

import logging
import secrets
from typing import Annotated

from doorman_client import Branding, Definition, Doorman, DoormanError, JsonFormatter, NotAllowed, Principal
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response

doorman = Doorman(
    Definition(
        name="notes",
        redirect_uris=["http://localhost:9100/callback"],
        home_url="http://localhost:9100/docs",
        resources={"note": ["read", "share", "delete"]},
        roles={"owner": ["note:read", "note:share", "note:delete"], "reader": ["note:read"]},
        branding=Branding(title="Notes", accent="#7e57c2"),
        endpoints={"jobs": "http://notes:9100/hooks/jobs"},
        accepts={"note-shared": "jobs"},
    )
)
handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter("notes"))
logging.basicConfig(level=logging.INFO, handlers=[handler])
app = FastAPI(title="notes")
notes: dict[str, str] = {}


@app.exception_handler(DoormanError)
async def refused(request: Request, error: DoormanError) -> Response:
    if error.status == 401 and "text/html" in request.headers.get("accept", "") and request.url.path != "/callback":
        return RedirectResponse("/login")
    return JSONResponse({"detail": error.detail}, error.status or 503)


@app.get("/login")
async def login() -> RedirectResponse:
    start = await doorman.sessions.start()
    return RedirectResponse(start.url, headers={"set-cookie": start.cookie})


@app.get("/callback")
async def callback(request: Request) -> RedirectResponse:
    cookie = await doorman.sessions.finish(str(request.url), request.headers)
    return RedirectResponse("/docs", headers={"set-cookie": cookie})


@app.get("/logout")
async def logout(request: Request) -> RedirectResponse:
    end = await doorman.sessions.end(request.headers)
    return RedirectResponse(end.url, headers={"set-cookie": end.cookie})


async def signed_in(request: Request) -> Principal:
    return await doorman.sessions.user(request.method, request.headers)


User = Annotated[Principal, Depends(signed_in)]


@app.post("/notes")
async def write(text: str, user: User) -> dict:
    id = secrets.token_urlsafe(16)
    await doorman.items.register("note", id, owner=user, role="owner")
    notes[id] = text
    return {"id": id}


@app.get("/notes")
async def mine(user: User) -> dict:
    return {id: notes[id] async for id in doorman.items.visible_to(user, "note:read") if id in notes}


@app.get("/notes/{id}")
async def read(id: str, user: User) -> dict:
    may = await doorman.items.can(user, ["note:read", "note:share", "note:delete"], id)
    if not may["note:read"]:
        raise NotAllowed("You may not read this note.")
    return {"text": notes.get(id), "may": may}


@app.post("/notes/{id}/share")
async def share(id: str, email: str, user: User) -> dict:
    await doorman.require(user, "note:share", id)
    reader = await doorman.members.invite(email)
    await doorman.items.grant("note", id, reader, "reader")
    await doorman.jobs.send("notes", "note-shared", {"note": id})
    return {"reader": reader}


@app.delete("/notes/{id}/share/{reader}")
async def unshare(id: str, reader: str, user: User) -> None:
    await doorman.require(user, "note:share", id)
    await doorman.items.revoke("note", id, reader, "reader")


@app.delete("/notes/{id}")
async def delete(id: str, user: User) -> None:
    await doorman.require(user, "note:delete", id)
    await doorman.items.delete("note", id)
    notes.pop(id, None)


@app.post("/hooks/jobs", status_code=204)
async def hook(request: Request) -> None:
    delivery = await doorman.deliveries.verify(request.headers, await request.body())
    logging.info("Delivery %s: %s from %s, attempt %s", delivery.id, delivery.name, delivery.sender, delivery.attempt)
