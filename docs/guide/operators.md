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

## Jobs and the dispatcher

Jobs and events are delivered by the `dispatcher` service: the same image as doorman, run as
`python -m app.bootstrap.dispatcher`, with no published port. The local stack runs two. It holds the secret of the
realm's `doorman-callbacks` client, `DOORMAN_CALLBACKS_SECRET` in `.env`, with which it asks Keycloak for each
receiver's callback token; the doorman API never holds it. Stopping it stops deliveries only: sends are still
accepted and wait, and an app can still cancel what it sent, which gives back what a job spent. Nothing else is marked
expired or cancelled, nothing else is given back, no record is removed, and no delivery line is written to the logs,
until a dispatcher runs again.

**`ALLOW_LOCAL_CALLBACKS`.** The bundled `compose.yaml` sets it to `true`, on `doorman` and on `dispatcher`, for
local development: apps may then declare plain-HTTP endpoints on any host, such as a container on this Docker
network, and the dispatcher no longer checks where a name points before it posts. Any real deployment must leave it
unset. With it on, any registered app can point an endpoint at a service inside doorman's network (Postgres,
Keycloak's admin, OpenFGA, Loki) or at another private address, and the dispatcher will post to it; and plain HTTP
shows callback tokens and payloads to anyone on the way.

## Data made by an older version

The realm (`deploy/keycloak/`) and the databases (`deploy/postgres/`) are created only on empty data. doorman makes
any table that is missing at start, but nothing reads the realm file again: a realm made before jobs and credits has
no `doorman-callbacks` client, so every registration fails (503), and apps registered before have no callback scope,
so nothing can be delivered to them. There is no migration. **Wipe the data once** before running this version on
data made by an older one.

A database made by a version from before 2026-12-06 that already has jobs and credits needs nothing done by hand:
it lacks only the table `outcome_lines` (the log lines of cancels and of skipped subscribers, kept until a dispatcher
writes them), no existing table changed, and doorman makes a missing table at start. Start doorman (the API) before
the dispatcher, as `compose.yaml` does; `alembic check` then finds nothing to change.

The wipe deletes every app, account, role and grant: the `database` volume (`doorman_database` on the local stack) holds
Keycloak's, doorman's and OpenFGA's data. Apps register again, and people are invited again.

```sh
grep -q '^DOORMAN_CALLBACKS_SECRET=' .env || printf 'DOORMAN_CALLBACKS_SECRET=%s\n' "$(openssl rand -hex 24)" >> .env
docker compose down
docker volume rm doorman_database
docker compose up -d --build
```

The first line adds the new secret to an older `.env`, without showing it. `docker compose down -v` instead deletes
all four volumes: the logs (`loki-data`, `alloy-data`) and Grafana's (`grafana-data`) too. Stop the apps running on
this stack's Docker network first (`docker compose down` in their folder), or the network cannot be removed. An app's
`.env` keeps the secret of its old registration: remove its `DOORMAN_CLIENT_SECRET` line before `doorman register`.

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

Disabling an app cancels, within about 30 seconds, the jobs and event copies it sent that are still waiting, and
returns their credits; what is sent to it waits while it is disabled, and may expire. Renewing a secret cancels nothing.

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

Any number of dispatchers may run beside them. The queue lives in Postgres, and a dispatcher claims a delivery under a
lock, so one delivery is taken by one dispatcher at a time.

| Across every dispatcher | In each dispatcher process |
|---|---|
| At most 4 attempts in flight to one receiver | 20 threads, so at most 20 attempts in flight |
| The sweep (the kept log lines, expiry, cancels, refunds, removing old records) runs in one at a time, every 30 seconds | Its own cache of callback tokens, each kept until a minute before it ends |
| The log lines of cancels and of skipped subscribers wait in `outcome_lines`, each taken and written by one dispatcher | |
| A receiver Keycloak gives no callback token waits a minute before it is tried again | A claim round visits receivers for at most about 5 seconds; while Keycloak does not answer, it ends after one |

The API writes no line about a delivery to Loki; a dispatcher does. With no dispatcher running, `outcome_lines` holds
at most about 10,000 rows: a request that adds one drops the oldest past that, unwritten. A row holds only the ID of
a delivery or of a publication.

A lease is a time written by the dispatcher that took the attempt, by its own clock, and read by the others, by
theirs, to know when it ran out: **every dispatcher's clock must be synced** (NTP). One whose clock runs ahead puts
back attempts still in flight, so their deliveries may be posted twice.

## Not done yet

- **A server deployment**: HTTPS (Caddy), Keycloak in production mode, a real mail provider, backups, a password
  policy in the realm, a request size limit at the proxy, and the client address taken from the proxy (otherwise
  everyone shares the per-address limits).
- **On a server**: `ALLOW_LOCAL_REDIRECTS` and `ALLOW_LOCAL_CALLBACKS` unset, the `doorman-operator` password sign-in
  turned off in favour of the device flow, and the `demo` user removed.
- **Log pushes from other machines**: `POST /logs` over HTTPS, with the token URL Alloy uses on Keycloak's public
  address.
- **Database migrations**: Alembic is installed with no revisions (`alembic.ini`, `app/bootstrap/migrations/`, an
  empty `versions/`); tables are still created on first start, and a schema change means updating the local database
  by hand. `env.py` reads `DATABASE_URL` and compares against `m0001_initial.TABLES`; `uv run alembic check` (or
  `docker compose exec doorman /srv/.venv/bin/alembic check`) says whether the database matches. The first revision
  is generated (`uv run alembic revision --autogenerate`) when going to production, and since the tables will already
  exist, the database is marked as at it (`alembic stamp <revision>`, once `alembic check` finds nothing to change)
  instead of running it.
- **Logs at scale**: pushed logs share Loki's one tenant and its 16 MiB/s ingestion limit with this machine's own.
  Each app may store 60 MiB a minute (1 MiB/s on average, up to twice that across a minute's boundary), so sixteen apps
  at full rate, or eight across a boundary, can crowd this machine's logs out. Not bounded yet: how many apps push at
  once; Loki's 3 MB/s per stream, which one app reaches by pushing its 60 MiB in under 20 seconds (Loki answers 429,
  doorman 503, Alloy retries); disk over the 7 days Loki keeps lines (up to about 590 GiB per app before compression);
  and this machine's own Alloy, which no limit applies to.
