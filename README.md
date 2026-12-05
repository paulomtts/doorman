# doorman

Sign-in and access control for our apps, so no app builds them again.

An app sends people to doorman to sign in, and asks it one question before it acts: may this person do this to this
item? Accounts, invitations, roles and who was given what live in doorman; the app keeps only its own data.

## What it does

- **Sign-in**: shared sign-in, password and reset pages, showing each app's own title, colour and logo.
- **Members only**: only people an app invites can sign in to it; a new account is emailed a link to set its password.
- **Permissions**: an app declares its item types, actions and roles, then asks whether a person may act on an item,
  or which items they may see. Roles are given app-wide or on one item.
- **Apps and operators**: an app registers itself with a one-time token from an operator, who can later disable it
  or renew its secret.
- **Logs**: an app's log lines reach a shared Grafana under the app's name.
- **Python SDK** (`clients/python`): every call above, plus a `doorman` command. Other languages call the HTTP API.

## Under the hood

| Tool | What it does for us |
|---|---|
| [Keycloak](https://www.keycloak.org/) | Accounts, sign-in pages and tokens; our image adds a login theme and a members-only step |
| [OpenFGA](https://openfga.dev/) | Who may do what on which item, one store per app |
| [PostgreSQL](https://www.postgresql.org/) | Stores Keycloak's, OpenFGA's and doorman's data |
| [FastAPI](https://fastapi.tiangolo.com/), [Uvicorn](https://www.uvicorn.org/) | doorman's HTTP API and its server |
| [SQLModel](https://sqlmodel.tiangolo.com/), [psycopg](https://www.psycopg.org/), [Alembic](https://alembic.sqlalchemy.org/) | doorman's tables, the Postgres driver, and schema checks |
| [HTTPX](https://www.python-httpx.org/), [PyJWT](https://pyjwt.readthedocs.io/) | Calls to the other services, and token checks (in doorman and the SDK) |
| [Grafana Loki](https://grafana.com/oss/loki/) | Stores log lines |
| [Grafana Alloy](https://grafana.com/docs/alloy/latest/) | Collects containers' log lines and sends them on |
| [Grafana](https://grafana.com/oss/grafana/) | Where people read the logs, signed in through Keycloak |
| [Mailpit](https://mailpit.axllent.org/) | Catches every email the local stack sends |
| [uv](https://docs.astral.sh/uv/), [MkDocs Material](https://squidfunk.github.io/mkdocs-material/) | Python packaging, and this documentation site |

## Run it locally

You need Docker and uv.

```sh
cp .env.example .env   # first time only; fill in every value
docker compose up -d --build
uv run --project clients/python python deploy/e2e.py   # optional end-to-end check, about a minute
```

doorman is then at http://localhost:8000 (API docs at `/docs`). This is a local development setup only: plain
HTTP, Keycloak in development mode, every port bound to this machine.

## Documentation

The guide is at https://paulomtts.github.io/doorman/ (or `uv run --group docs mkdocs serve`, then
http://127.0.0.1:8001).

- [Build an App](https://paulomtts.github.io/doorman/getting-started/build-an-app/): from an empty folder to a
  signed-in person, with notes, sharing and logs
- [Guide](https://paulomtts.github.io/doorman/guide/definition/): definition, sign-in, permissions, logs
- [For operators](https://paulomtts.github.io/doorman/operators/): the stack, letting apps in, cutting them off
- [Python SDK](https://paulomtts.github.io/doorman/reference/python-client/) and
  [HTTP API](https://paulomtts.github.io/doorman/reference/http-api/)
- Design notes, not published: `docs/project/`, `docs/rules/`, `docs/superpowers/specs/`

## Licence

MIT (`LICENSE`); the few files taken from Keycloak and xarch keep their own licences, listed in `THIRD_PARTY_NOTICES.md`.
