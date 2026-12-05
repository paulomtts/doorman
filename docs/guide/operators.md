# For operators

An operator runs doorman and decides which apps may use it. An operator is a Keycloak user with the realm role
`doorman-admin`; on the local stack, `demo` is one (its password is `DEMO_USER_PASSWORD` in the checkout's `.env`).

## Start the stack

At the root of the doorman checkout:

```sh
cp .env.example .env                                     # first time only; fill in every value
docker compose up -d --build
uv run --project clients/python python deploy/e2e.py     # optional: an end-to-end check, about a minute
```

| What | Address | Sign in with |
|---|---|---|
| doorman API (docs at `/docs`) | <http://localhost:8000> | a bearer token |
| Keycloak admin console | <http://localhost:8080> | `admin` / `KEYCLOAK_ADMIN_PASSWORD` |
| Grafana (logs) | <http://localhost:3000> | "Sign in with Keycloak": `demo` / `DEMO_USER_PASSWORD` |
| Mailpit (every email the stack sends) | <http://localhost:8025> | none |

This stack's own Alloy collects the logs of its containers, and of any container on this machine labelled
`doorman.logs=true`: in Grafana, `{service="doorman"}` or `{container="my-app-1"}`. Apps with their own Alloy push
theirs instead ([Logs](guide/logs.md)).

## Data made by an older version

The realm (`deploy/keycloak/`) and the databases (`deploy/postgres/`) are created only on empty data, and doorman's
tables only when missing. `docker compose down -v` deletes all data; the next start creates everything again. To keep
the data instead, bring it up to date by hand, as below.

### A realm made before branding and members-only sign-in

An older realm lacks the login theme, the `app-browser` and `app-reset-credentials` flows, and the client policy that
sends every app through the first: every account can sign in to every app. Run this once, at the checkout's root, with
the stack up on the new image (`docker compose up -d --build`):

```sh
uv run --project clients/python python deploy/keycloak/members_only.py
```

It signs in as Keycloak's administrator (`KEYCLOAK_ADMIN_PASSWORD` from `.env`) and adds only what is missing. It
stops, changing nothing, if a flow or policy of the same name differs, and changes nothing when run again. Apps
registered before it are covered at once.

### A `.env` and realm made before callback tokens

doorman calls apps back with a token Keycloak issues to the realm's `doorman-callbacks` client, whose secret is
`DOORMAN_CALLBACKS_SECRET` in `.env`; Compose refuses to start without it. Add it once, with a new random value, without
showing it:

```sh
grep -q '^DOORMAN_CALLBACKS_SECRET=' .env || printf 'DOORMAN_CALLBACKS_SECRET=%s\n' "$(openssl rand -hex 24)" >> .env
```

The realm file reads it only when the realm is created, so an older realm has no `doorman-callbacks` client, and every
registration fails (503) until it has one. Make the realm again with `docker compose down -v` then
`docker compose up -d --build`, which deletes all data; or, to keep the data, add the client by hand in the Keycloak
admin console as `deploy/keycloak/doorman-realm.json` describes it: confidential, service account only, "Full scope
allowed" off, only the `basic` default client scope and no optional one, access tokens lasting 300 seconds, and the
secret from `.env`. Registration gives each app an optional client scope `callback-<app>` on that client; apps
registered before have none.

### `doorman-service` with "full scope allowed"

In an older realm, doorman's own client keeps "full scope allowed", so its tokens carry every role it holds. To match
the current realm, in the Keycloak admin console open Clients, `doorman-service`, "Client scopes",
`doorman-service-dedicated`, "Scope": first add the six `realm-management` roles its service account holds, then turn
"Full scope allowed" off. In the other order, every admin call is refused.

### A database made by an older version

`docker compose exec doorman /srv/.venv/bin/alembic check` says whether the tables match the code. If not, these
statements bring a database from the first commit up to date, changing no data:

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

The last one, the index `POST /check/list` reads, is the only change since that call was added: on a database that has
everything else, run it alone. Registration tokens issued before tokens named their app register nothing: issue new
ones.

## Let an app in

Issue a one-time registration token for the app's name, and hand it to its developer privately:

```sh
uv run doorman issue-token notes
```

Run it wherever `doorman-client` is installed: in the app's folder, or at the checkout's root with
`uv run --project clients/python doorman issue-token notes`. It asks for your user name and password (or reads
`DOORMAN_OPERATOR` and `DOORMAN_OPERATOR_PASSWORD`), and shows the token. The developer then runs `doorman register`
([Your app's definition](guide/definition.md)); without the SDK, see [HTTP API](reference/http-api.md#register).

- The token works once, within 24 hours, and only for that name. Another name is refused and leaves it unused.
- An invalid or reserved name gets no token, nor does a name already registered (409, "That app name is already
  taken."), nor a name another app uses as its branding title (409, naming that app: it must change its title with
  `doorman update`, after being enabled if disabled).
- A name registered, or taken as a title, after its token was issued is still refused when the token is used (409 or
  422), and the token stays unused.
- The token is checked before anything else, so a registration without it tells nothing about which names exist.

### If a registration fails

A failed registration removes what it made and frees its token, so the same token can be sent again. Two cases need
you:

- **Every try answers 409, yet doorman has no app of that name.** Keycloak made the client but doorman never learned
  of it. Check that no app of that name is registered, and that no registration of it is still running:

    ```sh
    docker compose exec postgres psql -U keycloak -d doorman -c "SELECT id, client_uuid FROM apps WHERE id = 'notes'"
    ```

    A row means the name belongs to a registered app: delete nothing. No row: in the Keycloak admin console (realm
    `doorman`), open Clients, the client whose Client ID is the name, then Action, Delete. Then register again with
    the same token, if it has not expired.

- **The token is refused (401) after a registration that answered 500.** Postgres failed storing the app and again
  freeing the token: there is no app, the name is free, the token stays used. Issue a new token.

## Disable, enable, renew a secret

There is no command for these; they are calls on `Operator`, from a short script or a Python shell:

```python
import asyncio
from getpass import getpass

from doorman_client import Operator


async def main() -> None:
    async with Operator("demo", getpass()) as operator:
        await operator.disable("notes")              # False: refused at once, in doorman and Keycloak
        await operator.enable("notes")               # True: its tokens from before stay refused
        secret = await operator.renew_secret("notes")  # the old secret stops working


asyncio.run(main())
```

Hand a renewed secret to the app's developer without printing it: the app and its Alloy need it, and a restart.

**If an app's secret has leaked:** disable it, renew the secret, then enable it. Disabling first stops the holder at
once, in doorman and in Keycloak, while the renewal may still wait for the app's lock. Then look at
`await doorman.members.list()` and `await doorman.items.grants()` (as the app) for what the holder changed.

### How a cut-off works

- A disable refuses the app at once, even if it then answers 503. It wins over an enable that began before it: that
  enable answers `{"enabled": false}` and leaves the client off in Keycloak. Only a later enable lets the app back.
- Enabling a disabled app, or renewing its secret, sets a cut-off: every token issued at or before that second is
  refused from then on. The app should wait for the next second before fetching a new token; the Python SDK does so
  on a 401, and sends the request once more. Enabling an app that is already enabled cuts nothing off.
- Each request is checked when it arrives, and each change again, under the app's lock, just before it writes. A
  change refused there answers 422 ("The app is disabled.", or "…issued before the app's last cut-off: fetch a new
  token."); an update answers 401, and a log push 401 when checked just before its lines go to Loki.
- Once a disable, renewal or enable has returned, nothing let in on an old token changes anything, except when it
  answered 503 because the app's lock stayed busy: its flag or first cut-off is written, so nothing starting after it
  gets in, but a change already under way may still finish.
- Send a step again if it answers 503: a disable may have left the client on in Keycloak (doorman still refuses it),
  and a renewal may have left the old secret working.

## Clear a rate-limit counter

Counters live in doorman's database ([limits](reference/http-api.md#limits)). To clear one on the local stack, delete
its rows; for example every invitation count of `notes` today:

```sh
docker compose exec postgres psql -U keycloak -d doorman \
  -c "DELETE FROM rate_limit_hits WHERE key LIKE 'invite-day:notes%' OR key LIKE 'inbox-day:notes:%'"
```

## Several copies of doorman

doorman runs as one process today. What protects it lives mostly in Postgres and holds for any number of copies
behind one address: the rate limits and invitation caps, the app's lock (a Postgres advisory lock), the disabled flag
with its count of disables, the cut-off, and the registration tokens. These are per process:

| In each process | With several copies |
|---|---|
| The answers about people that checks reuse for 30 seconds, dropped by a role change made through that process | A role change, removal or disabled account shows in checks at once only on the copy that made it; elsewhere within 30 seconds |
| The line for one app's lock: at most 10 requests holding or waiting, each with its own Postgres connection | 10 per app per copy; the lock itself still lets one change through at a time |
| The places for log pushes: 8 in all, 2 per app | 8 and 2 per copy |
| Worker threads that those places and the lock line keep free | Per copy |
| The signing keys (kept 5 minutes) and doorman's own Keycloak admin token | Fetched by each copy; no rule depends on them |
| The clock, which sets cut-offs and limit windows | Every copy's clock, and Keycloak's, must agree to the second |
| Creating missing tables at start | Copies starting at once on an empty database may race; one fails and is restarted |

## Not done yet

- **A server deployment**: HTTPS (Caddy), Keycloak in production mode, a real mail provider, backups, a password
  policy in the realm, a request size limit at the proxy, and the client address taken from the proxy (otherwise
  everyone shares the per-address limits).
- **On a server**: `ALLOW_LOCAL_REDIRECTS` unset, the `doorman-operator` password sign-in turned off in favour of the
  device flow, and the `demo` user removed.
- **Log pushes from other machines**: `POST /logs` over HTTPS, with the token URL Alloy uses on Keycloak's public
  address.
- **Database migrations**: Alembic is installed with no revisions (`alembic.ini`, `app/bootstrap/migrations/`, an
  empty `versions/`); tables are still created on first start, and a schema change means updating the local database
  by hand. `env.py` reads `DATABASE_URL` and compares against `m0001_initial.TABLES`; `uv run alembic check` (or the
  container command above) says whether the database matches. The first revision is generated
  (`uv run alembic revision --autogenerate`) when going to production, and since the tables will already exist, the
  database is marked as at it (`alembic stamp <revision>`, once `alembic check` finds nothing to change) instead of
  running it.
- **Logs at scale**: pushed logs share Loki's one tenant and its 16 MiB/s ingestion limit with this machine's own.
  Each app may store 60 MiB a minute (1 MiB/s on average, up to twice that across a minute's boundary), so sixteen apps
  at full rate, or eight across a boundary, can crowd this machine's logs out. Not bounded yet: how many apps push at
  once; Loki's 3 MB/s per stream, which one app reaches by pushing its 60 MiB in under 20 seconds (Loki answers 429,
  doorman 503, Alloy retries); disk over the 7 days Loki keeps lines (up to about 590 GiB per app before compression);
  and this machine's own Alloy, which no limit applies to.
