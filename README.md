# doorman

Sign-in and access control for our apps, so no app builds them again.

- **Keycloak** does accounts, sign-in pages, app roles and tokens.
- **OpenFGA** holds who may do what on which item, one store per app.
- **doorman** (this repo, `app/`) is the API apps and operators use: registration, invitations, roles,
  resources, grants, permission checks.
- **`clients/python`** is the package a Python app installs to verify tokens and ask for permissions.

Design: `docs/superpowers/specs/2026-12-03-doorman-design.md`.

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
`docker compose down -v` deletes all data, after which the next start creates them again.

## Register an app

1. As an operator (a user with the realm role `doorman-admin`, signed in through the `doorman-operator`
   client), get a one-time token. Locally the `demo` user is one:

   ```sh
   read -rsp 'demo password: ' PASSWORD
   OPERATOR=$(curl -s http://localhost:8080/realms/doorman/protocol/openid-connect/token -d grant_type=password \
     -d client_id=doorman-operator -d username=demo --data-urlencode "password=$PASSWORD" | jq -r .access_token)
   TOKEN=$(curl -s -X POST http://localhost:8000/registration-tokens -H "Authorization: Bearer $OPERATOR" | jq -r .token)
   ```

2. The app registers itself with that token. The token works once and lasts 24 hours.

   ```sh
   curl -X POST http://localhost:8000/apps -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{
     "name": "billing",
     "redirect_uris": ["http://localhost:9999/callback"],
     "home_url": "http://localhost:9999/",
     "resource_types": {"invoice": ["view", "edit"]},
     "roles": {"viewer": ["invoice:view"], "editor": ["invoice:view", "invoice:edit"]}
   }'
   ```

   The answer holds `client_id` and `client_secret`. **The secret is shown once.**

3. The app signs people in with OpenID Connect (authorization code with PKCE) against
   `http://localhost:8080/realms/doorman`, and calls doorman with its own client-credentials token.

## What an app can call

All with the app's own token. A signed-in person's token is refused.

| Call | Does |
|---|---|
| `POST /invitations` `{email, roles}` | Adds a person (always as `member`); emails a setup link to a new account. Returns `user_id`. |
| `PUT` / `DELETE /users/{user_id}/roles/{role}` | App-wide role. Deleting `member` removes the person from the app, grants included. |
| `PUT` / `DELETE /resources/{type}/{id}` | Registers or deletes an item. Deleting removes its grants. |
| `PUT` / `DELETE /resources/{type}/{id}/grants/{user_id}/{role}` | A role on one item, for a member. |
| `POST /check` `{user_id, permission, resource_type, resource_id}` | `{"allowed": true}` or `false`. |
| `PUT /apps/self` | Changes the definition. Removing something in use is refused. |

Operators only: `POST /registration-tokens`, `POST /apps/{app}/disable`, `/enable`, `/secret`.

**Every app must verify the access token**: signature, issuer, expiry, audience its own client ID, `azp` its own
client ID, and the `member` role among its client roles. The last one is what makes the app invite-only. The
Python package does all of it (`clients/python/README.md`).

An item must be registered before it can be checked or granted on. Each app may make 600 requests a minute, and
invite one address three times a minute.

## Logs

Apps print to standard output. A container on this machine labelled `doorman.logs=true` is collected and shows
in Grafana under Explore (for example `{container="my-app-1"}`). For an app on another machine,
`deploy/alloy/remote-example.alloy` shows the shape; the endpoint it needs is not built yet.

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
- Log shipping from other machines.
- Database migrations: the tables are created on first start and nothing changes them later. Add Alembic before the
  first change to a table that holds real data.
- On a server also: a password policy in the realm, a request size limit at the proxy, and the client address taken
  from the proxy (the per-address limits would otherwise be shared by everyone).
