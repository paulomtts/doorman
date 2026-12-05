# doorman

Sign-in and access control for our apps, so no app builds them again.

- **Keycloak** does accounts, sign-in pages, app roles and tokens. Its image (`deploy/keycloak/`) adds a shared login
  theme that shows each app's branding, and a step that lets only an app's members sign in to it.
- **OpenFGA** holds who may do what on which item, one store per app.
- **doorman** (this repo, `app/`) is the API apps and operators use: registration, invitations, roles,
  resources, grants, permission checks.
- **`clients/python`** is the package a Python app installs to verify tokens and ask for permissions.

Design: `docs/superpowers/specs/2026-12-03-doorman-design.md`.

**Building an app on doorman?** Read the guide in `docs/guide/` (`uv run --group docs mkdocs serve`, then
http://127.0.0.1:8001), whose "Build an App" page builds `examples/notes` step by step: one FastAPI file with
sign-in, items, permission checks and sharing by invitation, and its own Alloy for logs.

**This is the local development setup only**: plain HTTP, Keycloak in dev mode, every port bound to this
machine. It is not ready for a server (see "Not done yet").

## Run it

```sh
cp .env.example .env   # first time only; fill in every value
docker compose up -d --build
uv run --project clients/python python deploy/e2e.py   # end-to-end check, about a minute
```

| What | Address | Sign in with |
|---|---|---|
| doorman API (docs at `/docs`) | http://localhost:8000 | a bearer token |
| Keycloak admin console | http://localhost:8080 | `admin` / `KEYCLOAK_ADMIN_PASSWORD` |
| Grafana (logs) | http://localhost:3000 | "Sign in with Keycloak": `demo` / `DEMO_USER_PASSWORD` |
| Mailpit (every email the system sends) | http://localhost:8025 | none |

The realm in `deploy/keycloak/` and the databases in `deploy/postgres/` are created only on empty data.
`docker compose down -v` deletes all data, after which the next start creates them again. So a realm imported
before keeps its old settings: in particular an older realm's `doorman-service` keeps "full scope allowed", so its
tokens carry every role it holds. To match the current realm without deleting data, in the admin console open
Clients, `doorman-service`, "Client scopes", `doorman-service-dedicated`, "Scope": add the six `realm-management`
roles its service account holds, then turn "Full scope allowed" off (in that order: without the roles every admin
call is refused).

### After pulling, on an older local database

Tables are created only when missing, so a database created by an older version keeps its old columns.
`docker compose exec doorman /srv/.venv/bin/alembic check` says whether it matches the code. If it does not, these
statements bring a database from the first commit up to date and change no existing data:

```sh
docker compose exec postgres psql -U keycloak -d doorman <<'SQL'
ALTER TABLE apps ADD COLUMN IF NOT EXISTS cut_off BIGINT;
ALTER TABLE rate_limit_hits ALTER COLUMN "window" TYPE BIGINT;
ALTER TABLE registration_tokens ADD COLUMN IF NOT EXISTS name VARCHAR NOT NULL DEFAULT '';
ALTER TABLE registration_tokens ALTER COLUMN name DROP DEFAULT;
CREATE INDEX IF NOT EXISTS ix_rate_limit_hits_window ON rate_limit_hits ("window");
ALTER TABLE apps ADD COLUMN IF NOT EXISTS disables BIGINT NOT NULL DEFAULT 0;
ALTER TABLE apps ALTER COLUMN disables DROP DEFAULT;
CREATE INDEX IF NOT EXISTS ix_grants_holder ON grants (app_id, user_id, type, resource_id);
SQL
```

The last statement (the index the item list reads, `POST /check/list`) is the only change since the list was added:
on a database that has everything else, run it alone.

Registration tokens issued before then name no app, so they register nothing: issue new ones.

### Once, on a realm made before branding and members-only sign-in

Keycloak reads `deploy/keycloak/doorman-realm.json` only when it creates the realm, so an older realm lacks the
theme, the `app-browser` and `app-reset-credentials` flows and the client policy that sends every app through the
first. Until they are added, Keycloak lets anyone with an account sign in to any app. With the stack up on the new
image (`docker compose up -d --build`):

```sh
uv run --project clients/python python deploy/keycloak/members_only.py
```

It signs in as Keycloak's bootstrap administrator (`admin` / `KEYCLOAK_ADMIN_PASSWORD` from `.env`), adds only what is
missing, stops without changing anything if a flow or policy of the same name differs, and changes nothing when run
again. It covers apps registered before it at once.

## Register an app

1. As an operator (a user with the realm role `doorman-admin`, signed in through the `doorman-operator`
   client), get a one-time token for the app's name. Locally the `demo` user is one. The Python SDK's command does it
   in one line, asking for the password (`uv run --project clients/python doorman issue-token billing`); by hand:

   ```sh
   read -rsp 'demo password: ' PASSWORD
   OPERATOR=$(curl -s http://localhost:8080/realms/doorman/protocol/openid-connect/token -d grant_type=password \
     -d client_id=doorman-operator -d username=demo --data-urlencode "password=$PASSWORD" | jq -r .access_token)
   TOKEN=$(curl -s -X POST http://localhost:8000/registration-tokens -H "Authorization: Bearer $OPERATOR" \
     -H 'Content-Type: application/json' -d '{"name": "billing"}' | jq -r .token)
   ```

2. The app registers itself with that token. The token works once, lasts 24 hours, and registers only the name it
   was issued for: another name is refused and leaves the token unused. An invalid or reserved name gets no token,
   and nor does a name already registered (409, "That app name is already taken."), or a name another app has as its
   branding title (409, naming that app: have it change its title, then issue the token). A name registered, or taken
   as a title, after its token was issued is still refused when the token is used (409 or 422), and the token stays
   unused. The token is checked before anything else is compared: without it, a registration tells nothing about
   which names and titles exist.

   ```sh
   curl -X POST http://localhost:8000/apps -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{
     "name": "billing",
     "redirect_uris": ["http://localhost:9999/callback"],
     "home_url": "http://localhost:9999/",
     "resource_types": {"invoice": ["view", "edit"]},
     "roles": {"viewer": ["invoice:view"], "editor": ["invoice:view", "invoice:edit"]},
     "branding": {"title": "Billing", "accent": "#7e57c2"}
   }'
   ```

   The answer holds `client_id` and `client_secret`. **The secret is shown once.**

   `branding` is optional, and so is each part: `title` (1 to 60 characters, not another app's name or title),
   `welcome` (up to 200, on the sign-in page only), `accent` (`#RRGGBB`, readable on white) and `logo` (a `data:` URI
   of a PNG, JPEG or WebP image, at most 48 KB once base64). Keycloak's sign-in, password and sign-out pages then show
   them, with a small "Sign-in by doorman" line; without branding they say "doorman". Emails stay plain doorman emails.

3. The app signs people in with OpenID Connect (authorization code with PKCE) against
   `http://localhost:8080/realms/doorman`, and calls doorman with its own client-credentials token. Only the app's
   members sign in: anyone else, on a fresh sign-in, through a session from another app, with `prompt=none`, or at the
   end of a password reset started from the app's page, gets a page saying the account is not a member of this app,
   and no code. Its "Sign in with another account" button ends that Keycloak session and shows the app's sign-in form
   again; the account just refused still gets no code. A refusal does not count towards locking the account.

### If a registration fails

A failed registration removes what it made and frees its token, so the same token can be sent again. Two cases need
an operator:

- **Every try answers 409, yet doorman has no app of that name.** Keycloak made the client, but doorman never
  learned it (Keycloak's answer was lost, or the clean-up failed too). Make sure no app of that name is registered,
  and that no registration of it is still running:

  ```sh
  docker compose exec postgres psql -U keycloak -d doorman -c "SELECT id, client_uuid FROM apps WHERE id = 'billing'"
  ```

  A row means the name belongs to a registered app: delete nothing. No row: in the Keycloak admin console
  (http://localhost:8080, realm `doorman`), open Clients, the client whose Client ID is the name, then Action,
  Delete. Then register again with the same token, if it has not expired.
- **The token is refused (401) after a registration that answered 500.** Postgres failed storing the app and again
  freeing the token: no app, the name is free, the token stays used. Issue a new token.

## What an app can call

All with the app's own token. A signed-in person's token is refused.

| Call | Does |
|---|---|
| `POST /invitations` `{email, roles}` | Adds a person (always as `member`); emails a setup link to a new account. Returns `user_id`, for any address. `email` may be a list of up to 100: returns `{"user_ids": {email: user_id}}`. |
| `PUT` / `DELETE /users/{user_id}/roles/{role}` | App-wide role. Deleting `member` removes the person from the app, grants included. |
| `PUT` / `DELETE /resources/{type}/{id}` | Registers or deletes an item. Deleting removes its grants. |
| `PUT` / `DELETE /resources/{type}/{id}/grants/{user_id}/{role}` | A role on one item, for a member. |
| `POST /resources/{type}/register` `{ids, owner?, role?}` | Registers up to 100 items; with `owner` and `role`, grants that role on each, only on an item that is new, has no grants yet, or on which the owner already holds that role: otherwise 409 and nothing changes. |
| `POST /resources/{type}/delete` `{ids}` | Deletes up to 100 items with their grants: all of them, or on a failure none. |
| `POST /resources/{type}/{id}/grant` / `revoke` `{user_ids, roles}` | Every role to (or from) every person on one item, at most 100 pairs. |
| `POST /users/{user_id}/roles/add` / `remove` `{roles}` | Up to 100 app-wide roles at once. |
| `POST /members/remove` `{user_ids}` | Removes up to 100 people, each as deleting their `member` role does. |
| `POST /check` `{user_id, permission, resource_type, resource_id}` | `{"allowed": true}` or `false`. `permission` may be a list of 1 to 20 different permissions of the item's type (a repeat counts once): `{"allowed": {permission: bool}}`, counted as one check. |
| `POST /check/list` `{user_id, permission, resource_type, after?, limit?}` | The IDs of the app's registered items of that type on which `/check` would answer `true`, a page at a time: `{"resource_ids": [...], "next": "…" or null}`. |
| `GET /members` | Everyone holding one of the app's roles, `member` or not: `user_id`, `email`, `roles`. |
| `GET /grants` | Every grant on the app's items: `resource_type`, `resource_id`, `user_id`, `role`. |
| `GET /apps/self` | The definition as last registered or updated successfully, in the shape it is sent. |
| `PUT /apps/self` | Changes the definition. Removing something in use is refused. |
| `POST /logs` | Log lines from the app's own Alloy (see "Logs"), stored under the app's name. |

Operators only: `POST /registration-tokens` `{name}`, `POST /apps/{app}/disable`, `/enable`, `/secret`.

The calls with lists do what the single calls one by one would, with the same refusals, in one request. Every entry is
checked first: one that would be refused refuses the call and nothing changes. Each entry counts against the limits
(the 600 changes a minute, and every invitation cap per address), and a call makes at most 100 changes; duplicates
count once. Long lists do not hold the app's lock for long: grants, invitations and removals take it for one person
or address at a time, and registering for one item at a time. Deleting a list is the exception: it holds the lock for
the whole list, so that a failure leaves every item in place and the same call can be sent again, and a very large
list delete can make the app's other changes wait. If Keycloak, OpenFGA or the mail fails part-way, the answer (503, or 422 for a refusal that came
part-way, such as a disable) says "The call stopped part-way: some of its changes may have been made"; every list
call is safe to send again.

The two listings are read-only and not paged: they are for finding what a leaked credential left behind, and each
app may call them 10 times a minute, counted apart from everything else. Each is a snapshot: `GET /grants` is read
from the database at once; `GET /members` is read from Keycloak role by role, page by page, so someone removed while
it is read can shift a page and leave another person out of that listing (list again to be sure).

```json
{"members": [{"user_id": "6f1c…", "email": "ana@example.com", "roles": ["member", "viewer"]},
             {"user_id": "93be…", "email": null, "roles": ["editor"]}]}
{"grants": [{"resource_type": "invoice", "resource_id": "123", "user_id": "6f1c…", "role": "editor"}]}
```

`email` is `null` for an account that has none. Deleting
`member` removes the person's grants even when their membership was already taken away in Keycloak by hand. An
invitation to someone who is not a member first takes away every grant and every role of the app they still hold
(left behind by a change made by hand in Keycloak), so they hold only `member` and the roles it names; if its mail
then fails, they are left with no role of the app at all. A member who is invited again keeps what they hold.

**Every app must verify the access token**: signature, issuer, expiry, audience its own client ID, `azp` its own
client ID, and the `member` role among its client roles. The last one is what makes the app invite-only. The
Python package does all of it (`clients/python/README.md`).

An item must be registered before it can be checked or granted on.

`POST /check/list` answers "which items can this person see?". An item is listed exactly when `/check` would answer
`true` for it at that moment: through an app-wide role or a grant on the item, never for a non-member, a disabled
account or an unknown ID (an empty page, with `next` null, whether or not the account exists), with the same answers
about the person, kept up to 30 seconds, that checks use. An undeclared type or permission, or a disabled app, is
refused as `/check` refuses it (422). Items come in order of their IDs (the database's order), at most `limit` (1 to
100, 100 if not given) a page. Send `next` back as `after` for the next page, until `next` is null; a page may hold
fewer items than asked for, even none, and still name a `next`, so stop only on null. Each page is read when it is
asked for: an item registered or granted meanwhile shows on a later page if its ID comes after the last one read.
A page asks OpenFGA about at most its own items (in batches of 50), and never reads more than one more ID than it holds
from the database.

Limits, per app: 600 requests a minute, and a separate 600 permission checks a minute (so checks cannot crowd out
changes), where each page of `POST /check/list` counts as one check; 10 listings a minute and 300 log pushes a minute, each counted apart from the rest; 60 MiB of log data a
minute (see "Logs"); 200 invitations a day; one address invited three times a minute and ten times a day. For the
address counts, case and a `+tag` are ignored.
Each client address has its own counters too, one for checks, one for listings, one for log pushes (600 a minute) and
one for the rest. A refused request is a 429 whose `Retry-After` says when the window (a minute, or the UTC day) ends.
A call with lists counts once for each change it makes, against the app's and the address's counters, and each address
it invites against every invitation count: over a limit, the whole call is refused and nothing it would have added is
kept.

A request body over 256 KiB is refused with 413 before it is read further or its token checked, whether it declares
its length or comes in chunks; `POST /logs` keeps its own 2 MiB cap.

The three-a-minute count takes every attempt. The two daily caps keep only invitations that succeed: each invitation
is counted before it runs, so several at once cannot pass a cap together, and given back if it fails (or is refused by
a cap). An invitation cut short by doorman's process dying stays counted. To clear a counter on the local stack,
delete its rows, for example every invitation count of `billing` today:

```sh
docker compose exec postgres psql -U keycloak -d doorman \
  -c "DELETE FROM rate_limit_hits WHERE key LIKE 'invite-day:billing%' OR key LIKE 'inbox-day:billing:%'"
```

## Cut an app off

`POST /apps/{app}/disable` refuses the app at once, even if it then answers 503, and it wins over an enable that
began before it: that enable answers `{"enabled": false}` and leaves the client off in Keycloak. Only an enable asked
for afterwards lets the app back. `/enable` (of a disabled app) and `/secret` set a cut-off: any token issued at or
before that second is refused afterwards, so an app should wait for the next second before fetching a new token. The
Python client does so on a 401: it waits for the next second, fetches a new token and sends the request once more.
Enabling an app that is already enabled cuts nothing off.

Nothing admitted on an old token changes anything once a disable, a renewal or a re-enable has returned, except
when it answers 503 because the app's lock stayed busy: its flag or first cut-off is written, so nothing that starts
after it gets in, but a change already under way may still finish after the answer. The gate
checks the token when a request arrives, and every change checks again, holding the app's lock, just before it
writes: the app must still be enabled and the token newer than the cut-off. A change refused there answers 422
("The app is disabled.", or "…issued before the app's last cut-off: fetch a new token."), and an update 401. A log
push is checked again just before its lines go to Loki (401).

If an app's secret has leaked: **disable**, then renew the **secret**, then **enable**. Disabling first stops the
holder at once, in doorman and in Keycloak, while the renewal may still wait for the app's lock. Send a step again
if it answers 503: a disable may have left the client on in Keycloak (doorman still refuses it), and a renewal may
have left the old secret working. Then use
`GET /members` and `GET /grants` to look for what the holder changed.

## Logs

Apps print to standard output, and their lines show in Grafana under Explore.

- **This project's containers, and any container on this machine labelled `doorman.logs=true`**, are collected by
  this stack's Alloy: `{service="doorman"}`, `{container="my-app-1"}`.
- **An app with its own stack**, here or on another machine, runs its own Alloy with
  `deploy/alloy/remote-example.alloy`. That Alloy signs in as the app (client credentials, the app's client ID and
  secret) and sends the lines of its containers labelled `doorman.push=<client ID>`, and only those, so several apps
  can share a machine, to `POST /logs`; they show as `{app="billing"}`, with each line's `service` and `container`
  beside it (`{app="billing"} | container="billing-api-1"`). Use only one of the two labels on a container: one with
  both is stored twice. From another machine this needs HTTPS, which comes with the server deployment.

What doorman does with a push:

- It refuses exactly what every other app call refuses (a disabled app, a token from before a cut-off, a person's
  token, a client that is not a registered app), before reading the body; and it looks at the app again just before
  the lines go to Loki, so a disable or a cut-off that lands while the body arrives or is read stops them (401). One
  that lands during the call to Loki itself does not: that window is as long as Loki takes to answer.
- The server sets the `app` label from the token. Every other label the sender sends is dropped, except `service`
  and `container`, which are kept as structured metadata beside the line, never as labels, so any number of values
  costs Loki no index. They are whatever the sender says: a pushed line can carry the same `service` or `container`
  as one of this machine's containers. A stream selector such as `{container="my-app-1"}` matches only this
  machine's lines, since pushed lines have no such label; a filter such as `| container="my-app-1"` matches both, and
  `{app=...}` tells them apart. The sender's own structured metadata and `X-Scope-OrgID` are ignored. Loki makes up
  no `service_name` label (`discover_service_name: []`).
- A whole batch is refused (400, and Alloy drops it) if a line is dated more than an hour ago or more than five
  minutes ahead, a line is over 256,000 bytes, a stream's labels are over 4 KiB, or `service` or `container` is not a
  plain name. Lines are checked as they are read, so a bad batch stops at its first bad line.
- A body is at most 2 MiB as sent and 2 MiB unpacked, 1,000 streams and 50,000 lines; a body that says it unpacks to
  more is refused before it is unpacked, and one with more streams or lines as soon as it is read that far (413).
  Alloy sends at most 1 MiB of lines a batch, so 50,000 lines is reached only by lines under 21 bytes on average.
  Only what Alloy sends is taken: snappy-compressed protobuf (Loki's push protocol).
- Each app may store 60 MiB of log data a minute, counted as Loki counts it: each line and the `service` and
  `container` beside it, in bytes. A batch that would pass it is refused whole and not counted: 429, with
  `Retry-After` saying when the minute ends. Alloy (v1.22.0, checked live) retries a 429 on its own backoff, from half
  a second and doubling, up to ten times (about eight and a half minutes in all), and ignores `Retry-After`; so a
  batch refused near the end of a minute is stored once the next one starts.
- Neither the token nor the lines are logged. Loki stays unpublished; only doorman writes to it.
- A push holds a place from before its body is read until Loki answers: eight places in all, two per app, so pushes
  cannot take the threads checks and changes need and one app cannot take every place; with none free the answer is
  503. A body must arrive within 10 seconds (408 otherwise), and the call to Loki times out after 10 seconds
  without progress (to connect, to send, or between parts of its answer). If Loki is down, fails, or is over its
  limits (429), the answer is 503 and Alloy retries. If Loki refuses the lines for good (any other 4xx, such as a
  line over an hour older than the newest line already stored for the app), the answer is 400 and Alloy drops them.
  Loki still keeps the lines of that batch it did accept (checked live), so such a batch is stored in part. A batch
  resent after a 503 is not stored twice: Loki ignores a line identical to one it holds (checked live).

After an app's secret is renewed, or the app is re-enabled, its Alloy needs the new secret and a restart.

## Several copies of doorman

doorman runs as one process today. Most of what protects it lives in Postgres and holds for any number of copies
behind one address: the rate limits and invitation caps, the app's lock (a Postgres advisory lock), the disabled flag
with its count of disables, the cut-off, and the registration tokens. These do not; each copy has its own:

| In each process | With several copies |
|---|---|
| The answers about people that checks reuse for 30 seconds, dropped by a role change made through that process | A role change, a removal or a disabled account shows in checks at once only on the copy that made it; on the others within 30 seconds |
| The line for one app's lock: at most 10 requests holding or waiting, each with its own Postgres connection | 10 per app per copy, so 10 × copies waiting requests and connections for one busy app; the lock itself still lets one change through at a time |
| The places for log pushes: 8 in all, 2 per app | 8 and 2 per copy: 2 × copies pushes of one app in flight at once, and as many threads per copy |
| Worker threads (the server's default pool) that the places and the lock line keep free | Per copy |
| The signing keys, kept 5 minutes, and doorman's own Keycloak admin token | Fetched by each copy; no rule depends on them |
| The clock, which sets cut-offs and limit windows | Every copy's clock, and Keycloak's, must agree to the second |
| Creating missing tables at start | Copies starting at once on an empty database may race to create them; one fails and is restarted |

## Work on the code

```sh
uv run xarch check --strict && uv run ruff check && uv run pytest
(cd clients/python && uv run pytest && uv run ruff check)
```

Read `AGENTS.md` before adding files.

## Not done yet

- Server deployment: HTTPS (Caddy), Keycloak in production mode, a real mail provider, backups.
- On a server: `ALLOW_LOCAL_REDIRECTS` unset, the `doorman-operator` password sign-in turned off in favour of
  the device flow, and the `demo` user removed.
- Log pushes from other machines: `POST /logs` over HTTPS (Caddy), with the token URL Alloy uses on the public
  Keycloak address.
- Database migrations: Alembic is installed with no revisions (`alembic.ini`, `app/bootstrap/migrations/`, an empty
  `versions/`), and the tables are still created on first start. The first revision is generated
  (`uv run alembic revision --autogenerate`) when the project goes to production; until then a schema change means
  updating the local database by hand. `app/bootstrap/migrations/env.py` reads `DATABASE_URL` and compares against
  the tables in `m0001_initial.TABLES`, online or offline (`--sql`); `uv run alembic check` says whether the database
  matches them. The image ships `alembic.ini`, so the same commands run in the container
  (`docker compose exec doorman /srv/.venv/bin/alembic check`). At production the tables will already exist, created
  at start: the first revision must be reconciled with them, by marking the database as at that revision
  (`alembic stamp <revision>`) once `alembic check` finds nothing to change, instead of running it.
- Pushed logs share Loki's one tenant and its 16 MiB/s ingestion limit with this machine's own logs. Each app may
  store 60 MiB a minute (1 MiB/s on average, up to twice that across a minute's boundary), so sixteen apps at their
  full rate, or eight across a boundary, can still crowd this machine's own logs out. Not bounded yet: how many apps
  push at once; Loki's 3 MB/s limit per stream, which one app reaches by pushing its minute's 60 MiB in under 20
  seconds (Loki answers 429, doorman 503, and Alloy retries); the disk used over the 7 days Loki keeps lines (up to
  about 590 GiB per app before Loki compresses it); and this machine's own Alloy, which no limit applies to.
- On a server also: a password policy in the realm, a request size limit at the proxy, and the client address taken
  from the proxy (the per-address limits would otherwise be shared by everyone).
