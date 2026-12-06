# Build an App (step by step)

This page builds `examples/notes`, file by file: a FastAPI app where people sign in, write notes and share them by
email. Each step shows the code, then a **Why?** panel. When you are done you will have used:

- `Definition` and `Branding`, and the `doorman register` and `doorman invite` commands
- `doorman.sessions`: sign-in, sign-out, and who is signed in
- `doorman.items`: `register`, `visible_to`, `can`, `grant`, `revoke`, `delete`
- `doorman.require` and `doorman.members.invite`
- `JsonFormatter`, and your own Alloy sending the app's logs to doorman
- `doorman.jobs.send` and `doorman.deliveries.verify`: a job doorman delivers to your app

Two people run commands here. The **operator** runs doorman and hands out registration tokens; the **app developer**
(you) writes the app. On the local stack you are usually both, and the operator account is `demo`.

```text
examples/notes/
├── pyproject.toml   # Step 0
├── app.py           # Steps 1, 3, 5, 6, 8
├── Dockerfile       # Step 7
└── compose.yaml     # Step 7
```

---

## Step 0 — Before you start

You need Python 3.12 or later, [uv](https://docs.astral.sh/uv/), Docker with Compose, and a checkout of the doorman
repository with its stack running. Starting the stack is the operator's job, done once, at the checkout's root
([For operators](../operators.md)):

```sh
cp .env.example .env    # then fill in every value
docker compose up -d --build
```

Make the app's folder two levels inside the checkout, `examples/notes`, and write `pyproject.toml` in it:

```toml title="pyproject.toml"
[project]
name = "notes"
version = "0.1.0"
description = "A small notes app on doorman, in one file: sign-in, items, checks, sharing by email and logs."
requires-python = ">=3.12"
dependencies = ["doorman-client", "fastapi>=0.115", "uvicorn>=0.30"]

[tool.uv]
package = false

[tool.uv.sources]
doorman-client = { path = "../../clients/python", editable = true }
```

Then, in that folder:

```sh
uv sync
```

???+ question "Why install the SDK from a path?"
    `doorman-client` lives in the doorman repository, in `clients/python`, and is not on PyPI. From a folder outside
    the checkout, point `path` at your checkout's `clients/python` instead. `package = false` says this folder is an
    app, not a library: `uv sync` installs what it needs and nothing of its own.

!!! tip "If `notes` is taken"
    App names are unique on a stack, and so are branding titles. If someone already ran the example on yours, pick
    another name and title, and use them wherever this page says `notes` and `Notes`.

---

## Step 1 — Describe your app

Create `app.py`:

```python title="app.py (part 1 of 4)"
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
    )
)
handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter("notes"))
logging.basicConfig(level=logging.INFO, handlers=[handler])
app = FastAPI(title="notes")
notes: dict[str, str] = {}
```

???+ question "Why a definition?"
    It is everything doorman needs to know about your app, in one place: its name, where Keycloak may send people back
    to after sign-in, what it protects (`note`, with three actions) and which roles may do what. A permission is
    always `"<type>:<action>"`, such as `note:share`. Everyone you invite also holds `member`, doorman's own role,
    which needs no declaring.

    `Branding` puts the app's title and colour on Keycloak's sign-in page. The logging lines write each log line as
    JSON, for Step 7. The notes live in a dictionary: doorman never stores your data, only who may do what with it.

    Make one `Doorman` per app and share it. Settings it is not given come from `DOORMAN_*` variables, then `.env`:
    the defaults point at the local stack, and the secret arrives in Step 2.

---

## Step 2 — Register it

**The operator**, anywhere `doorman-client` is installed (this folder will do), issues a one-time token for the name:

```sh
uv run doorman issue-token notes
```

It asks `Operator:` (type `demo`) and the password (`DEMO_USER_PASSWORD` in the checkout's `.env`), and shows:

```text
A one-time token that registers 'notes', until 2026-12-06 14:03 UTC:

uxF2EOng…

Hand it to the app's developer, who runs `doorman register <module:object>` and pastes it when asked.
```

**You**, in the app's folder, send the definition with it:

```sh
uv run doorman register app:doorman
```

It asks for the token, then answers `Registered 'notes'. Its secret is in .env, readable only by you; keep that file
out of git.` (The JSON lines the `doorman` commands print before their answer are `httpx`'s, logged because `app.py`
sets up logging when it is imported.)

???+ question "Why a token, and why does the secret go straight to `.env`?"
    Only an operator can let a new app in, and the token they hand you registers that one name, once, within 24 hours.
    `app:doorman` says where your `Doorman` is (`module:object`, as `uvicorn` names apps), so the command sends exactly
    the definition in your code. doorman gives the app's secret only once; the command writes it to `.env` as
    `DOORMAN_CLIENT_SECRET`, readable only by you, and never prints it.

---

## Step 3 — Sign people in

Add to `app.py`:

```python title="app.py (part 2 of 4)"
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
```

???+ question "Why so little code for sign-in?"
    Keycloak shows the sign-in page and checks the password; the SDK does the rest. `start` sends the browser to
    Keycloak, `finish` takes it back on the redirect address and sets a session cookie, `user` says who is signed in
    on each request, and `end` signs them out here and at Keycloak. The calls take plain values (a URL, headers) and
    give back `Set-Cookie` values, so they fit any framework.

    Every refusal is a `DoormanError` with an HTTP `status`, so one exception handler answers them all. A browser
    asking for a page without a session goes to `/login`; everything else gets JSON. A `status` of `None` means
    doorman could not be reached: a 503, never a refusal.

!!! warning "In production"
    Make sign-out a `POST`, and keep access logs off for `/callback`: its address carries the sign-in code. Each
    deployment uses one redirect address ([Sign people in](../guide/sign-in.md#one-redirect-address-per-deployment)).

---

## Step 4 — Invite yourself and sign in

Only members of your app can sign in to it. **You**, in the app's folder, invite yourself:

```sh
uv run doorman invite app:doorman you@example.com
```

```text
you@example.com 752e9269-e83f-4cb9-a532-44afe901d5c1
Invited 1 to 'notes'. A new account is emailed a link to set its password.
```

Open Mailpit, <http://localhost:8025>, follow the email's link, choose a password and give your name. Then start the app:

```sh
uv run uvicorn app:app --port 9100 --reload
```

Open <http://localhost:9100/login>. Keycloak's sign-in page says **Notes**, in the accent colour. Sign in, and you land
on the app's `/docs`, signed in.

???+ question "Why must I be invited?"
    Keycloak holds the accounts of every app, and refuses to sign anyone in to yours who is not its member: they see a
    page saying so, and your code never hears of them. `invite` adds a member; an address with no account gets one,
    with an email to set its password.

---

## Step 5 — Notes, and who may read them

Add to `app.py`:

```python title="app.py (part 3 of 4)"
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
```

`--reload` restarts the app, which forgets who was signed in: open <http://localhost:9100/login> again (Keycloak signs
you straight back in). In `/docs`, "Try it out" on `POST /notes` with some text, then on `GET /notes/{id}` with the
`id` it gave:

```json
{"text": "hello", "may": {"note:read": true, "note:share": true, "note:delete": true}}
```

???+ question "Why register each note?"
    doorman answers only about items it knows, so a note is registered when it is made, and `owner=user,
    role="owner"` gives its writer the `owner` role on it in the same request. `visible_to` lists the notes a person
    may read. `can` asks about several permissions in one request; its answer reads as a dictionary, and is true only
    if every one is held. `can` never raises: anything but a clear yes is `False`.

---

## Step 6 — Share, unshare, delete

Add the last part of `app.py`:

```python title="app.py (part 4 of 4)"
@app.post("/notes/{id}/share")
async def share(id: str, email: str, user: User) -> dict:
    await doorman.require(user, "note:share", id)
    reader = await doorman.members.invite(email)
    await doorman.items.grant("note", id, reader, "reader")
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
```

Share a note with another address from `/docs`. That person gets an invitation email, sets a password and signs in at
`/login` (in a private window, or after `/logout`). They can read that note and no other, and its `may` says they
cannot share or delete it.

???+ question "Why `require` here and `can` before?"
    `require` raises `NotAllowed` unless doorman clearly says yes, and the exception handler makes that a 403: one
    line guards a route. `can` gives an answer to look at, as `read` does to show what else the person may do. A grant
    is a role on one item: `reader` on this note gives `note:read` on this note only.

    In this demo, anyone who owns a note can invite any address to the app. A real app decides who may invite whom.

---

## Step 7 — Run it in Docker, with its logs

Stop `uvicorn` (it holds port 9100). Write a `Dockerfile`:

```dockerfile title="Dockerfile"
FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
COPY --from=client . /srv/clients/python
WORKDIR /srv/examples/notes
COPY pyproject.toml uv.lock ./
RUN UV_PYTHON_DOWNLOADS=never uv sync --frozen --no-cache
COPY app.py ./

USER nobody
CMD [".venv/bin/uvicorn", "app:app", "--host", "0.0.0.0", "--port", "9100", "--no-access-log"]
```

and a `compose.yaml` that runs the app next to its own Alloy:

```yaml title="compose.yaml"
name: doorman-example-notes

services:
  notes:
    build:
      context: .
      additional_contexts:
        client: ../../clients/python
    env_file: .env
    environment:
      DOORMAN_URL: http://doorman:8000
      DOORMAN_REALM_URL: http://keycloak:8080/realms/doorman
    ports:
      - "127.0.0.1:9100:9100"
    labels:
      doorman.push: notes
    networks: [doorman]
    restart: unless-stopped

  alloy:
    image: grafana/alloy:v1.22.0
    command: ["run", "--storage.path=/var/lib/alloy/data", "/etc/alloy/config.alloy"]
    environment:
      DOORMAN_LOGS_URL: http://doorman:8000/logs
      DOORMAN_TOKEN_URL: http://keycloak:8080/realms/doorman/protocol/openid-connect/token
      DOORMAN_CLIENT_ID: notes
      DOORMAN_CLIENT_SECRET: ${DOORMAN_CLIENT_SECRET}
    volumes:
      - ../../deploy/alloy/remote-example.alloy:/etc/alloy/config.alloy:ro
      - /var/run/docker.sock:/var/run/docker.sock:ro
      - alloy-data:/var/lib/alloy/data
    networks: [doorman]
    restart: unless-stopped

networks:
  doorman:
    name: doorman_default
    external: true

volumes:
  alloy-data:
```

Then, in the app's folder:

```sh
docker compose up -d --build
```

Sign in again at <http://localhost:9100/login>. To read the app's logs, open Grafana, <http://localhost:3000>, choose
"Sign in with Keycloak" and sign in as `demo`, then **Explore**, **Loki**, and the query `{app="notes"}`.

???+ question "Why its own Alloy?"
    Alloy reads the lines of the containers labelled `doorman.push=notes`, your app's client ID, and only those, and
    sends them to doorman, signed in as your app with its own secret. doorman files them under your app's name,
    whatever the lines claim, so no app writes into another's logs, and apps sharing a machine never send each
    other's lines. Both containers join doorman's Docker network, where doorman and Keycloak are reached by their
    names; the browser still uses `localhost`. `--no-access-log` keeps the sign-in code out of the logs.

---

## Step 8 — Hand work to a job

Sharing a note can start work that should not hold up the answer, such as a notification. Send it as a job, and let
doorman deliver it to your app. In `app.py`, add an endpoint and the job to the definition:

```python title="app.py (the definition)"
        branding=Branding(title="Notes", accent="#7e57c2"),
        endpoints={"jobs": "http://notes:9100/hooks/jobs"},
        accepts={"note-shared": "jobs"},
```

send the job at the end of `share`, before its `return`:

```python title="app.py (in share)"
    await doorman.jobs.send("notes", "note-shared", {"note": id})
```

and add the route doorman posts it to:

```python title="app.py (at the end)"
@app.post("/hooks/jobs", status_code=204)
async def hook(request: Request) -> None:
    delivery = await doorman.deliveries.verify(request.headers, await request.body())
    logging.info("Delivery %s: %s from %s, attempt %s", delivery.id, delivery.name, delivery.sender, delivery.attempt)
```

Send the new definition, then rebuild:

```sh
uv run doorman update app:doorman
docker compose up -d --build
```

Share a note again: `docker compose logs notes` shows the delivery's line.

???+ question "Why a job, and why `verify`?"
    doorman keeps the job and posts it to the endpoint, trying again while the app does not answer with a 2xx.
    `verify` checks the callback token that comes with each delivery; anything else raises `Unauthenticated`, which
    the exception handler answers with a 401. A delivery may arrive more than once, always with the same ID.
    `http://notes:9100` is the container's name on
    doorman's Docker network: the local stack allows plain HTTP there, a server does not
    ([Jobs and events](../guide/jobs-and-events.md)).

---

## Done

Next:

- [Sign people in](../guide/sign-in.md) - the session calls in full, production settings, several processes
- [Items, permissions and members](../guide/permissions.md) - every call, and lists of values in one request
- [Your app's definition](../guide/definition.md) - branding, settings, changing the definition later
- [Jobs and events](../guide/jobs-and-events.md) - sending, publishing, receiving and retries
- [Python SDK](../reference/python-client.md) - errors, limits and every class
