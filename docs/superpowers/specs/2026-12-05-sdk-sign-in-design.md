# Sign-in in the SDK, and a one-file example

Status: **approved** by the owner on 2026-12-05 ("YES" to the sketch of `app.py` and this order of work). It replaces
the SDK-session parts of `2026-12-04-app-login-and-sdk-design.md`.

## Intent

The owner, 2026-12-05: the example app "is huge and overly complicated and rarely ever demonstrates the SDK itself."
It was big because the SDK cannot sign anyone in, so the app hand-wrote that. Close the gap, then write the example as
one short file.

**Goals.** An app signs people in and out with a few SDK calls: no OAuth code, no token handling, no cookie text of its
own. **Non-goals** (later): the shared Keycloak theme, per-app branding, refusing non-members at Keycloak.

## Approaches

| Where the session lives | Trade-off | |
|---|---|---|
| Encrypted tokens in the cookie | No store, but each renewal needs a new cookie, so the app must copy a header onto every response; cookies can outgrow 4 KB | Rejected |
| **Random id in the cookie, tokens in a store the SDK renews** | Matches the approved sketch; memory by default, so several processes need a shared store | **Chosen (builder's call, told to the owner)** |

## Calls

Framework-free: plain values in and out, no web framework imported, no new dependency.

```python
start = await doorman.sessions.start()                 # .url, .cookie (a Set-Cookie value)
cookie = await doorman.sessions.finish(url, headers)   # url: the callback URL as received
principal = await doorman.sessions.user(method, headers)
end = await doorman.sessions.end(headers)              # .url, .cookie
```

- One deployment uses one redirect address: `Doorman(redirect_uri=...)` or `DOORMAN_REDIRECT_URI`, else the
  definition's first `redirect_uris` entry; it must be one the definition lists, and the cookie's name, `Secure` and
  the allowed `Origin` all come from it. `start` also accepts one, listed and on the same origin (changed 2026-12-05
  after review: the first entry alone gave a definition listing localhost and https the wrong cookies on one of them).
  `finish` reads only the query of the URL it is given, so a proxy that changes the scheme or host breaks nothing.
- `start`: authorization code flow with PKCE (S256) and a random `state`, kept in a 10-minute cookie.
- `finish`: refuses a wrong or missing `state`, an `error` answer and a failed code exchange with `Unauthenticated`.
  Makes a new random session id every time. An account that is not a member gets `NoAccess` and no session.
- `user`: for any method but `GET`, `HEAD` and `OPTIONS`, first requires an `Origin` header equal to the app's origin,
  else `NotAllowed`. No session or an ended one is `Unauthenticated`. Renews the access token when it is about to
  expire, keeping the new tokens in the store.
- `end`: forgets the session, clears the cookie and gives Keycloak's sign-out address.
- Browser-facing addresses use the issuer; the SDK's own calls to Keycloak use the realm URL.

**Cookies.** `HttpOnly`, `SameSite=Lax`, `Path=/`, named after the app (localhost shares cookies across ports). With an
`https` redirect address also `Secure` and the `__Host-` prefix.

**Store.** `async get(key) -> str | None`, `async set(key, value, seconds)`, `async delete(key)`; passed to `Doorman`,
in memory by default. The key is a digest of the session id. The stored value holds tokens, so a shared store is as
sensitive as the app's secret. In memory, a restart drops sessions; Keycloak's own session usually signs people back in
without a password.

No secret, token, code or cookie value appears in a log line, error or `repr`.

## Several permissions in one request

The owner, 2026-12-05: "a user may want to collect multiple permissions simultaneously in the same request. That would
save some consecutive requests." Then: "No need for a new function. Base function may accept single or list."

```python
await doorman.items.can(user, "note:read", note_id)                  # True
await doorman.items.can(user, ["note:read", "note:share"], note_id)  # {"note:read": True, "note:share": False}
```

The owner then, on a list answer always being truthy in Python: "Or you could create custom behavior for an iterable."
So the list answer is a `dict` subclass that is true only when **every** permission asked for is held:

```python
may = await doorman.items.can(user, ["note:read", "note:share"], note_id)
if may: ...                # holds both
if may["note:read"]: ...   # holds this one
```

No new method and no new route. `POST /check` takes `permission` as a string or a list of 1 to 20; a string answers
as today, a list answers `{allowed: {permission: bool}}`. One item, all permissions of one resource type. Each answer is
what a single check would give, with the same refusals; a bad permission fails the whole request. It counts as one
request against the check allowance.

## Lists in the other calls

Second step, built after the one above. The owner, 2026-12-05: "Same applies to other functions." Shown the table below
and the rules under it, they answered "Yes". The same functions, no new SDK names.

| Call | One or a list of | With a list |
|---|---|---|
| `require` | permissions | all must be held; an empty list is an error, never a pass |
| `items.register`, `items.delete` | item ids | `owner` and `role` apply to every id |
| `items.grant`, `items.revoke` | people, roles | every person with every role, on one item |
| `members.invite` | email addresses | returns `{email: user_id}`; `roles` apply to each |
| `members.add_role`, `members.remove_role` | roles | one person |
| `members.remove` | people | |

`visible_to`, `verify`, the definition and operator calls do not change.

- **doorman takes the lists**, not only the SDK: one call is one request. The single-value routes keep working.
- **Checked first:** one bad entry refuses the whole call and nothing changes.
- **Limits count per entry**: rate limits and invitation caps cannot be got round with a list.
- **At most 100 changes** per call (ids, people × roles, roles, emails or people).
- **Outage halfway** (Keycloak, OpenFGA, mail): some changes may be done; the error says so, and repeating the call is
  safe.
- A long list must not hold the app's lock so long that its other changes time out. Exception **(call, 2026-12-05)**:
  deleting a list of items holds it for the whole list, because that keeps a half-finished delete safe to send again. A
  very large one can make the app's other changes wait.
- An empty list changes nothing; duplicates count once.
- Route and body shapes are the builder's call.

## The example

`examples/notes`: `app.py` (about 70 lines), `compose.yaml` with Alloy, `Dockerfile`, `pyproject.toml`. Plain FastAPI,
JSON routes, tried from FastAPI's own `/docs` page after signing in. Notes in a dictionary. No templates, storage layer,
settings module or JSON definition files. It shows: definition, sign-in and sign-out, create (`items.register`), list
(`items.visible_to`), read (`items.can` with a list), share (`members.invite`, `items.grant`), unshare, delete, JSON logs.

Member management, definition updates and operator actions are shown in the docs, not in the app.
