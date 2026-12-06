# doorman-client

doorman's Python SDK. Every route doorman serves is a method here: an app writes no HTTP call, handles no token and
declares no wrapper class. It works with any framework, or none. Python 3.12 or later; every method is async.

```
uv add "doorman-client @ git+<this repository>#subdirectory=clients/python"
```

## The app

```python
from doorman_client import Branding, Definition, Doorman

doorman = Doorman(
    Definition(
        name="notes",
        redirect_uris=["http://localhost:9100/callback"],
        home_url="http://localhost:9100/",
        resources={"note": ["read", "write", "manage"], "workspace": ["create", "manage"]},
        roles={"admin": ["workspace:create", "workspace:manage"], "owner": ["note:read", "note:write", "note:manage"]},
        branding=Branding(title="Notes", logo="static/logo.png", accent="#7e57c2", welcome="Sign in to Notes"),
    )
)
```

`branding` changes how Keycloak's sign-in pages look for the app; every part is optional, and the pages say "doorman"
without it. `title` is 1 to 60 characters and not another app's name or title; `welcome` up to 200, shown on the
sign-in page only; `accent` is `#RRGGBB` and must read on white (4.5:1). `logo` is a file path or the bytes of a PNG,
JPEG or WebP image, at most 48 KB once base64; it is read when the `Definition` is made and sent as a `data:` URI. A
relative path is read from the working directory, not from the code's folder (`Path(__file__).parent / "logo.png"`
reads it from beside the code); a missing file is a `ValueError` saying so.
doorman checks every value, and the theme checks them again. It is part of the definition: sent by `register` and
`update`, and compared by `matches()`.

Settings left out are read from the environment, then from `.env` in the current folder:

| Variable | Default |
|---|---|
| `DOORMAN_URL` | `http://localhost:8000` |
| `DOORMAN_REALM_URL` | `http://localhost:8080/realms/doorman` (Keycloak's realm) |
| `DOORMAN_ISSUER` | what the realm publishes |
| `DOORMAN_CLIENT_ID` | the definition's name |
| `DOORMAN_CLIENT_SECRET` | none: `doorman register` writes it |
| `DOORMAN_REDIRECT_URI` | the definition's first `redirect_uris` entry: this deployment's (see "Signing people in") |

Make one `Doorman` at start-up and share it. `async with doorman:` closes its connections at the end and warns, at the
start, when the code's definition and doorman's differ. From synchronous code, `asyncio.run(...)` each call: one
`Doorman` works across event loops.

## Register, once

An operator issues a one-time token for the app's name, and hands it to you:

```sh
uv run doorman issue-token notes
```

It signs in with `DOORMAN_OPERATOR` and `DOORMAN_OPERATOR_PASSWORD` from the environment or `.env`, and asks for
whichever is missing, the password without echo; there is no option to give the password on the command line. It
shows the token, which is what it is for, and nothing else secret. Then, where your `.env` lives:

```sh
uv run doorman register myapp.main:doorman
```

It asks for the token without echo (or reads `DOORMAN_REGISTRATION_TOKEN`, or `--token <token>`), sends the definition
and writes `DOORMAN_CLIENT_SECRET` to `.env`, readable only by you, keeping every other line; the secret is never
shown. It refuses if `.env` already has a secret; if doorman no longer knows the app, remove that line and run it again. From code: `registration = await doorman.register(token)`.

After changing the definition in code:

```sh
uv run doorman update myapp.main:doorman
```

or `await doorman.definition.update()`. `await doorman.definition.read()` gives what doorman holds, and
`await doorman.definition.matches()` whether it is the code's. doorman is never changed by itself.

To invite people from the command line, as the app (each new account is emailed a link to set its password):

```sh
uv run doorman invite myapp.main:doorman ana@example.com bo@example.com --role editor
```

## Signing people in

```python
start = await doorman.sessions.start()  # send the browser to start.url, with start.cookie
cookie = await doorman.sessions.finish(url, headers)  # on the redirect address: the URL as received
user = await doorman.sessions.user(method, headers)  # on each request: a Principal
end = await doorman.sessions.end(headers)  # send the browser to end.url, with end.cookie
```

Plain values in and out, so any framework works: `headers` is any mapping or list of name-value pairs, and each
cookie is a `Set-Cookie` value to send back. With FastAPI:

```python
@app.get("/login")
async def login():
    start = await doorman.sessions.start()
    return RedirectResponse(start.url, headers={"set-cookie": start.cookie})


@app.get("/callback")
async def callback(request: Request):
    cookie = await doorman.sessions.finish(str(request.url), request.headers)
    return RedirectResponse("/", headers={"set-cookie": cookie})


async def signed_in(request: Request) -> Principal:
    return await doorman.sessions.user(request.method, request.headers)
```

Sign-in is Keycloak's authorization code flow with PKCE; Keycloak returns the browser to this deployment's redirect
address (see below). The browser keeps only a random session ID, in an `HttpOnly`,
`SameSite=Lax` cookie named after the app (`Secure` and `__Host-` over https); the tokens stay in a store, and the
access token is renewed shortly before it expires. `finish` raises `Unauthenticated` for a sign-in this browser did not
start or that went wrong, and `NoAccess` for someone who is not a member. Keycloak itself refuses someone who is not
a member of the app with a page saying so, before any code reaches the app; `NoAccess` still covers a token renewed
after the person was removed, which Keycloak issues without roles. `user` raises `NotAllowed` for any method but
`GET`, `HEAD` and `OPTIONS` without an `Origin` header equal to the app's, so other sites cannot act in a person's
name; `Unauthenticated` when there is no session, or Keycloak ended it. `end` ends the session here and at Keycloak,
which then sends the browser to `home_url`.

**One redirect address per deployment.** The cookie's name, its `Secure` flag and the origin a change must come from
all follow from one address: `Doorman(..., redirect_uri=...)`, else `DOORMAN_REDIRECT_URI`, else the definition's first
`redirect_uris` entry. It must be one the definition lists (else `ValueError` at start-up), and `start(redirect_uri)`
refuses an address that is not listed or is on another origin. To develop on localhost and serve over https with one
definition, list both and let each deployment name its own:

```python
Definition(name="notes", redirect_uris=["http://localhost:9100/callback", "https://notes.example.com/callback"], ...)
```

```sh
DOORMAN_REDIRECT_URI=https://notes.example.com/callback   # in production; on your machine, leave it unset
```

If Keycloak refuses the app's own credentials (a wrong or renewed secret), `finish` and `user` raise a plain
`DoormanError` naming them and keep the session: it is no fault of the person's, and signing in again would not help.

The store is in memory, at most 100,000 sessions (the oldest go first): a restart signs people out of the app (Keycloak usually signs them straight back in), and
several processes need a shared one, given as `Doorman(..., store=...)`: any object with `async get(key)`,
`async set(key, value, seconds)` and `async delete(key)` (see `doorman_client.Store`). It holds people's tokens, so
guard it like the app's secret.

## People and their tokens

```python
user = await doorman.verify(token)  # Principal(user_id, roles, claims)
user = await doorman.require(token, "note:read", note_id)
await doorman.require(user, "note:share", note_id)  # a Principal: only asks doorman
await doorman.require(user, ["note:read", "note:share"], note_id)  # every one must be held; [] is a ValueError
```

`verify` raises `Unauthenticated` (401) for a token that is not a valid access token issued to this app, and
`NoAccess` (403) for a person who is not a member. `require` also asks doorman, and raises `NotAllowed` (403) for
anything but a clear yes. With FastAPI, for example:

```python
@app.get("/notes/{note_id}")
async def read(note_id: str, authorization: str = Header("")):
    try:
        user = await doorman.require(authorization.removeprefix("Bearer "), "note:read", note_id)
    except DoormanError as refused:
        raise HTTPException(refused.status or 503, refused.detail)
```

`status` is `None` when doorman or Keycloak could not answer: show that as 503, never as a refusal.

## Items

```python
await doorman.items.register("note", note_id)  # once per item, before any check on it
await doorman.items.register("note", note_id, owner=user, role="owner")  # and grant, in one request
await doorman.items.grant("note", note_id, user, "reader")  # user: a Principal or a user ID
await doorman.items.revoke("note", note_id, user, "reader")
await doorman.items.delete("note", note_id)  # and every grant on it

if await doorman.items.can(user, "note:write", note_id):
    ...  # never raises: errors are False, and logged
may = await doorman.items.can(user, ["note:read", "note:write"], note_id)  # one request, up to 20 of one type
if may:
    ...  # only when every one is held
if may["note:read"]:
    ...  # Permissions reads as {"note:read": True, "note:write": False}
readable = [i async for i in doorman.items.visible_to(user, "note:read")]  # walks every page
grants = await doorman.items.grants()  # [Grant(item_type, item_id, user_id, role)]
```

With `owner` and `role`, registering is one request that doorman checks fully before changing anything. It grants the
owner the role only on an item that is new, has no grants at all (an earlier call that stopped part-way), or on which
the owner already holds that role, so sending the same call again is safe; an item someone else holds a role on is
refused with a 409 and nothing changes. The SDK never deletes an item to undo a failure.

## Members

```python
user_id = await doorman.members.invite("ana@example.com", ["admin"])  # a new account gets a setup email
await doorman.members.add_role(user_id, "admin")
await doorman.members.remove_role(user_id, "admin")
await doorman.members.remove(user_id)  # every role and grant in the app goes
members = await doorman.members.list()  # [Member(user_id, email, roles)]
```

## One value or a list

The calls that change things take one value or a list, with no other name to learn. A list is one request:

```python
await doorman.items.register("note", [a, b, c], owner=user, role="owner")  # owner and role apply to each
await doorman.items.delete("note", [a, b])
await doorman.items.grant("note", note_id, [ana, bo], ["reader", "commenter"])  # everyone gets every role
await doorman.items.revoke("note", note_id, ana, ["reader", "commenter"])
user_ids = await doorman.members.invite(["ana@example.com", "bo@example.com"], "editor")  # {email: user_id}
await doorman.members.add_role(user_id, ["admin", "editor"])
await doorman.members.remove_role(user_id, ["admin", "editor"])
await doorman.members.remove([ana, bo])
```

- Text is always one value: `"reader"` is one role, never six letters. A list is any iterable but text or bytes.
- doorman checks every entry first: one it would refuse refuses the whole call, and nothing changes. A list does
  what the single calls one by one would, with the same refusals.
- At most 100 changes per call (ids, people times roles, roles, addresses or people), checked before sending and by
  doorman. Each entry counts against the limits as a single call would, so a list is no way round them. Duplicates
  count once; an empty list changes nothing.
- If Keycloak, OpenFGA or the mail fails part-way, some changes may have been made: the `DoormanError` says so
  ("stopped part-way"), is not sent again by itself, and sending the same call again is safe.

## Credits

```python
await doorman.credits.create("ai:user-42", capacity=100, refill=Steady(100, per=HOUR))  # safe at every start
taken = await doorman.credits.take("ai:user-42", 3, key=request_id)  # Take(ok, left, retry_after)
await doorman.credits.give("ai:user-42", 3)  # back, never above the capacity
await doorman.credits.charge("ai:user-42", 40)  # whatever it holds: may go below zero
balance = await doorman.credits.read("ai:user-42")  # Balance(name, amount, capacity, refill)
page = await doorman.credits.list(prefix="ai:")  # one page of up to 100, in name order
await doorman.credits.delete("ai:user-42")
```

Refill is `Never()`, `Steady(amount, per=seconds)` or `Reset(DAILY)` (`WEEKLY`, `MONTHLY`). Every call but `list`
takes one name or a list of up to 100, and `take`, `give` and `charge` a mapping `{name: amount}`: all or none. A
short `take` is `ok=False`, not an error; `take`, `give`, `charge` and `read` answer 404 for a name doorman does not
hold. `list` returns one page: while a page holds 100, pass its last name as `after` for the next.

## Jobs and events

Declare where doorman delivers, which jobs the app takes and which events it publishes, in the definition:

```python
Definition(
    name="shop",
    ...,
    endpoints={"jobs": "https://shop.example.com/hooks/jobs"},
    accepts={"print-label": "jobs", "refund": Accept("jobs", from_apps=["billing"])},
    publishes={"order-shipped": ["crm"]},  # the apps that may subscribe
)
```

```python
job = await doorman.jobs.send("shop", "print-label", {"order": 7}, key="label:7")  # Sent(id, charged)
published = await doorman.events.publish("order-shipped", {"order": 7})  # Published(id, copies, skipped, charged)
await doorman.events.subscribe("shop.order-shipped", endpoint="jobs")  # in crm; also unsubscribe, subscriptions
status = await doorman.deliveries.get(job.id)  # DeliveryStatus; also list(status=, publication=) and cancel


@app.post("/hooks/jobs")  # the endpoint
async def hook(request: Request) -> Response:
    delivery = await doorman.deliveries.verify(request.headers, await request.body())  # Delivery, or Unauthenticated
    work.put_nowait(delivery)  # an asyncio.Queue your own task reads: answer 2xx within 10 seconds
    return Response(status_code=204)
```

Delivery is at least once: a delivery may arrive again, always with the same `id`. `spend=` on `send` and `publish`
takes credits from the sender's balances, and gives them back if nothing is delivered. `verify` checks the callback
token; the body is not signed. The guide's "Jobs and events" page has the rest: statuses, retries, pace and security.

## Logs and health

```python
await doorman.logs.send(["invoice 7 paid", LogLine("earlier", at=then)], service="worker")
up = await doorman.health()
```

`logs.send` speaks Loki's push protocol to `POST /logs`, in batches under a mebibyte; doorman keeps only the `service`
and `container` labels. An app with its own Alloy needs none of this. `JsonFormatter("notes")` formats `logging`
records as JSON lines with the verified person's `user_id`.

## Operators

On the command line, `doorman issue-token <app name>` (see "Register, once"). From code:

```python
from doorman_client import Operator

operator = Operator("ops")  # password from DOORMAN_OPERATOR_PASSWORD; or Operator(token=...)
issued = await operator.issue_token("notes")  # RegistrationToken(name, token, expires_at)
await operator.disable("notes")  # False: no longer enabled
await operator.enable("notes")  # True
secret = await operator.renew_secret("notes")
```

Never put a password on a command line; read it from the environment or `getpass`.

## Errors and retries

Every refusal is a `DoormanError` with `status` (`None` when nothing came back), `detail` (doorman's reason) and, for
`429` and `503`, `retry_after`. No error, `repr` or log line holds a secret, a password or a token.

The app's token is fetched by itself and renewed 30 seconds before it expires. When an operator renews the secret or
re-enables the app, doorman refuses every token issued in or before that second; the SDK then waits for the next
second, fetches a new token and sends the call once more. Nothing else is retried: a call that timed out may have
taken effect.

Names and IDs go into URLs as one path segment each: `/`, `.` and `..` are refused with `ValueError`, everything else
is escaped.

## Limits doorman applies

600 checks (a list of permissions counts as one) and 600 changes a minute per app (each entry of a list counts), 10
listings (`members.list`, `items.grants`) a minute, 3 invitations a minute and 10 a day per inbox, 200 invitations a
day (each address of a list counts), 10 registrations a minute per address. Credit calls: 6,000 a minute per app, each
distinct name counting once and a page of `list` once. Sends: 600 a minute per app, each app sent to counting once and
a publish once. Subscribing, unsubscribing, and `deliveries.get` and `cancel` with a list count once per distinct event
or ID, as changes. An app holds at most 1,000,000 balances and 200 subscriptions; stale subscriptions (their endpoint
removed, or the publisher no longer listing the app) make no copy but still count: `unsubscribe` them. A payload is at
most 64 KiB. `doorman_client.routes` lists every route
with the method that calls it.
