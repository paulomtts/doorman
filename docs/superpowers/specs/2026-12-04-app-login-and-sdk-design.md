# Sign-in through doorman, and a new Python SDK

Status: **being rewritten.** Later on 2026-12-04 the owner switched back to Keycloak's screens with one shared theme
("Yes, switch back to Keycloak screens, with the shared theme"). Everything below about apps' own screens, passwords
passing through doorman, password links and password sessions is **withdrawn**: do not build it. Nothing here is built. Where it differs from
`2026-12-03-doorman-design.md`, this document wins.

## Intent

The owner, 2026-12-04:

1. "Your SDK is horrible. It should be seamless and very easy to use. Instead, you have the user declaring a class and
   making manual HTTP calls. […] I didn't see anything about registering things to Doorman, […] and it should all be
   doable via the SDK."
2. "Each app must handle its own login screen. That means that nobody would go to key cloak before going through
   doorman itself." Then: "We're just going to go with apps serving their own login screens. The only thing is that
   they're going to forward us the passwords. apps are responsible for their own safety."

**Goals.** An app developer writes no HTTP call, no token handling and no OAuth code. A person signing in to an app
sees only that app's screens.

**Non-goals.** Single sign-on between apps. Two-factor and social sign-in. A server deployment. An SDK for other
languages.

**Anti-goals.** An app that can get a login from Keycloak without doorman. A developer who must read Keycloak
documentation.

## Approaches

| Sign-in screen | Trade-off | |
|---|---|---|
| doorman serves HTML the app sends | The app's script would run on doorman's address and could read every app's passwords | Rejected |
| doorman serves its own form, the app sets logo, colours, wording | Apps never see passwords; little design freedom | Offered, recommended, not chosen |
| **The app serves its screen and forwards email and password** | Full freedom; every app sees the passwords typed into it | **Chosen by the owner** |

| How doorman gets tokens (tested on Keycloak 26.8.2) | Trade-off | |
|---|---|---|
| **A login client only doorman holds, then standard token exchange as the app** | Tokens identical to today's; an app cannot skip doorman | **Chosen** |
| Password grant on the app's own client | Simpler, but the app can call Keycloak itself and skip doorman's checks | Rejected |
| Older token exchange | Needs preview features switched on | Rejected |

No custom Keycloak code is needed. The Keycloak sign-in add-on decided earlier is **cancelled**: doorman refuses
non-members itself.

## Accepted risk

A person has one password for every app. An app that logs, stores or leaks what is typed into its screens exposes that
person in every other app they belong to. The same app receives its own password-reset links, so it could set a
member's password. **Apps are trusted with passwords** (owner). The guide says this plainly, and says that registering
an app means trusting whoever writes it.

One limit protects the operator, not apps: **an account that holds `doorman-admin` or any `grafana-*` role, directly,
through a group or through another role, cannot sign in or set its password through an app.** Operators use a separate
account for apps.

## doorman

New routes. All but `GET /config` need the app's own token, so only a registered, enabled app can use them.

| Route | Body | Answer |
|---|---|---|
| `POST /sessions` | `email`, `password`, optional `client_ip` | `access_token`, `refresh_token`, `expires_in`; 401 otherwise |
| `POST /sessions/refresh` | `refresh_token` | the same |
| `DELETE /sessions` | `refresh_token` | 204 |
| `POST /password-requests` | `email` | 202 whether or not anything was sent |
| `POST /passwords` | `token`, `password` | 204; 422 with the rule the password broke; 410 for a link that cannot be used |
| `GET /config` | (no token) | the token issuer, so an app needs only doorman's address |

**Sign-in.** First doorman checks, through the admin API, that the account exists, is enabled, has finished setup, is a
member of the calling app and holds no operator role. Only then is the password sent to Keycloak, so an app cannot test
the password of, or lock, an account that is not its member. Every refusal is the same 401 and is held back to the same
minimum time, so neither the words nor the timing say why. doorman signs in with its own login client (confidential, its
secret only with doorman, full scope so the token's audience lists the person's apps), exchanges that token for the
app's using the app's secret, read from Keycloak and stored nowhere, and checks `member` again; if it refuses, it ends
the session it opened. Tokens look as they do today.

**Refresh and sign-out** always use the calling app's own credentials, never a client named inside the token.

**Password links.** Invitations and "forgot password" send mail **from doorman** that names the app and links to the
app's own page, `<password_url>#token=…`. The token is after `#`, which browsers never send to a server, so it does not
land in web server logs, Loki or Referer headers.

- Random, single use, valid 24 hours, stored only as a digest, bound to the app and the account, never returned to an
  app. One open link per account and app: a new one voids the old.
- Checked again **when it is used**: the account enabled and still a member, no operator role, the app enabled.
- Setting a password, removing the member, or disabling the account or the app voids the account's other open links.
- Setting a password marks the email verified, clears Keycloak's required actions and ends every session of that
  account.
- "Forgot password" sends only to a member of the app who has **signed in to that app, or set a password through it,
  before**, so an app cannot mail reset links to people who never used it. An invitation still never mails an active
  account.

**Rules for passwords:** at least 12 characters, not the email address. First and last names become optional.

**Limits.** Each app's counts are its own. Accounts are counted by account, not by the typed address; unknown addresses
by the address in lower case.

| What | Limit |
|---|---|
| Sign-in, one account from one `client_ip` | 5 in 15 minutes |
| Sign-in, one account, whatever `client_ip` says (an app can say anything) | 20 in 15 minutes |
| Sign-in, one `client_ip` across all accounts | 30 in 15 minutes |
| Sign-in, one app | 300 a minute |
| "Forgot password", one account | 3 in 15 minutes and 10 a day |

Existing invitation caps stay. Keycloak's lockout stays (10 failures, then a growing wait), but its "two failures within
a second" rule is turned off, because a double click would trip it.

**Removing someone.** Removing a member ends their sessions in that app (doorman lists the app client's sessions and
deletes theirs). A disabled account or app cannot sign in or refresh.

**Definition.** `redirect_uris` and `home_url` go away; `password_url` is new and required: HTTPS, with no query or
fragment; `http://localhost` only with `ALLOW_LOCAL_REDIRECTS`, as today. App clients lose the browser sign-in and the
password grant, and gain token exchange. There is no production data: apps registered on a local stack are wiped and
registered again, not converted.

**Keycloak realm file.** The login client; first and last name optional; the password rules; the lockout change;
Keycloak's own "forgot password" off. The account console stays, for operators. doorman needs mail settings (Mailpit
locally). Its current Keycloak rights appear to be enough; a live run must confirm it.

## The SDK

Still `doorman-client`, rewritten. It is the only thing an app talks to doorman through. One setting, `DOORMAN_URL`,
plus the secret that registration returns.

**Tied to no framework.** The owner, 2026-12-04: "you should not couple it to any particular framework such as FastAPI.
is just an SDK." It imports no web framework and takes and returns plain values, so it works the same from FastAPI,
Django, a script or a worker. It ships no routes, no pages and no framework dependencies.

```python
from doorman_client import Definition, Doorman

doorman = Doorman(Definition(
    name="notes",
    password_url="http://localhost:9100/set-password",
    resources={"note": ["read", "write"], "workspace": ["create", "manage"]},
    roles={"admin": ["workspace:create", "workspace:manage"], "editor": ["note:read", "note:write"]},
))

# in your login handler
session = await doorman.sessions.sign_in(email, password)
cookie = doorman.sessions.seal(session)

# on later requests
person, new_cookie = await doorman.sessions.resume(cookie)
await doorman.require(person, "note:read", "note", note_id)

# anywhere
await doorman.items.register("note", note_id, owner=person, role="editor")
async for note_id in doorman.items.visible_to(person, "note:read"):
    ...
```

An API that receives a bearer token calls `await doorman.verify(token)` instead of the session calls.

**Registering**, once, with the operator's token:

```sh
uv run doorman register myapp.main:doorman --token <token>
```

It registers the definition and writes the secret to `.env` (readable only by you) without printing it.
`await doorman.register(token)` does the same from code and returns the secret.

**Changing the definition:** `uv run doorman update myapp.main:doorman`. At start-up the SDK warns if the code and
doorman differ; it never changes doorman by itself, so an old instance cannot undo a newer definition.

**Everything else**, as methods (exact names follow the code as built):

| | |
|---|---|
| `doorman` | `verify`, `require`, `can`, `register` |
| `doorman.items` | `register`, `delete`, `grant`, `revoke`, `visible_to` (walks all pages), `grants` |
| `doorman.members` | `invite`, `add_role`, `remove_role`, `remove`, `list` |
| `doorman.sessions` | `sign_in`, `seal`, `resume`, `sign_out` |
| `doorman.passwords` | `request`, `set` |
| `doorman.definition` | `read`, `update` |

Errors are one type, `DoormanError`, with `status` and `detail`.

**Sessions.** `seal` turns a session into an encrypted string holding the refresh token, safe to put in a cookie or any
store; `resume` checks it and renews when needed, handing back a new string when the app must store it again. Access
tokens are kept in memory. No session store is needed, so several copies of an app work. The key comes from the app's
secret, so renewing the secret signs everyone out. A session ends after 30 minutes unused or 10 hours in all
(Keycloak's defaults). The SDK never logs a password or token.

**What each app does itself**, because it depends on the app's framework:

- Its login, "forgot password" and set-password screens. The set-password page reads the token from after `#` with a
  few lines of script.
- Setting the cookie: `HttpOnly`, `Secure` and `SameSite=Lax`, named with the `__Host-` prefix (without `Secure` or the
  prefix on localhost).
- Refusing forged requests: on `POST`, `PUT`, `PATCH` and `DELETE`, accept the cookie only with an anti-forgery token or
  an `Origin` header that matches the app.
- Allowing only same-site paths in any "go here after sign-in" parameter.

The guide shows each of these once, and the example app does them.

**Logs** stay with the app's own Alloy, as today. The SDK sets up JSON logging in one call and prints the Alloy
configuration.

**Operator actions** (registration tokens, disable, enable, renew) are in the package too, on a separate `Operator`
object that needs an operator's sign-in, never an app's secret. The owner, 2026-12-04: "every action that a user could do
via the API must be usable via the SDK."

## What changes elsewhere

- The example app and the tutorial are rewritten on the new SDK.
- Rules, decision matrices and Lean proofs. New rules for sign-in, sessions and password links. Existing ones that
  change: INV-27 (addresses and the local switch), INV-29 (how app clients are set up), INV-30 (apps may now set a
  password, through a link), INV-31 (the setup mail is doorman's), INV-37 (passwords and refresh tokens now pass through
  doorman), and INV-26 where "at once" is claimed. "Any account can sign in to any app" is closed.
- A new audit, then `xarch check`, `xarch review`, proofs and the full tests.
- `deploy/e2e.py` signs in through doorman instead of Keycloak's pages (Grafana still uses Keycloak).

## Known limits

- **Password guessing at Keycloak remains possible outside doorman**, as it is today: the operator client accepts a
  password directly, and Grafana's page and Keycloak's account console exist. Keycloak's lockout applies. Closing it
  belongs to the server deployment (keep those paths private).
- An app keeps its client secret, so it can refresh a session at Keycloak without doorman. A removed member's new tokens
  carry no `member` role, so the SDK refuses them.
- Someone who knows a member's email can still lock that account for minutes with enough wrong passwords.
- A removed member's current access token lasts up to 5 minutes, as today. `can` refuses at once in the doorman process
  that made the change, within 30 seconds in any other.
- Someone who has never signed in to an app and forgets their password cannot reset it from that app.

## Left to the builder

Names of internal modules, table layout for password links and mail wording; anything not stated above that does not
change what an app developer or a person signing in sees.
