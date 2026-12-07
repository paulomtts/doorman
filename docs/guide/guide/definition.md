# Your app's definition

The `Definition` is everything doorman knows about your app. It lives in your code, and doorman keeps the copy it was
last sent.

```python
from pathlib import Path

from doorman_client import Branding, Definition, Doorman

doorman = Doorman(Definition(
    name="notes",
    redirect_uris=["http://localhost:9100/callback", "https://notes.example.com/callback"],
    home_url="http://localhost:9100/",
    resources={"note": ["read", "share", "delete"], "folder": ["create"]},
    roles={"owner": ["note:read", "note:share", "note:delete"], "reader": ["note:read"], "admin": ["folder:create"]},
    branding=Branding(title="Notes", logo=Path(__file__).parent / "logo.png", accent="#7e57c2", welcome="Sign in to Notes"),
))
```

| Field | Rule |
|---|---|
| `name` | The app's name and client ID: 2 to 40 lowercase letters, digits or hyphens, starting with a letter. Not `doorman`, `grafana` or one of Keycloak's own clients (`account`, `broker`, …), nor one of these followed by a hyphen |
| `redirect_uris` | Where Keycloak may send people back after sign-in. Each deployment uses one ([Sign people in](sign-in.md#one-redirect-address-per-deployment)) |
| `home_url` | Where Keycloak sends people after sign-out |
| `resources` | Each item type with its actions. A permission is `"<type>:<action>"` |
| `roles` | Each role with the permissions it gives. `member`, which everyone invited holds, is doorman's own and needs no declaring |
| `branding` | Optional: how Keycloak's pages look for your app |
| `endpoints` | Optional: where doorman delivers your jobs and events, each address by a name ([Jobs and events](jobs-and-events.md#1-declare-endpoints-jobs-and-events)) |
| `accepts` | Optional: the jobs your app takes, each with its endpoint and the other apps that may send it |
| `publishes` | Optional: the events your app publishes, each with the apps that may subscribe |

## Branding

Every part is optional; without branding, the sign-in pages say "doorman".

| Part | Rule |
|---|---|
| `title` | 1 to 60 characters, not another app's name or title |
| `welcome` | Up to 200 characters, on the sign-in page only |
| `accent` | `#RRGGBB`, readable on white (4.5:1) |
| `logo` | A file path or the bytes of a PNG, JPEG or WebP image, at most 48 KB once base64. A relative path is read from the working directory: `Path(__file__).parent / "logo.png"` reads it from beside the code |

Emails stay plain doorman emails.

## Register, update, compare

**You**, the app developer, run these in the folder where your `.env` lives. `app:doorman` names the module and the
`Doorman` in it, as `uvicorn` names apps.

| Command | Does |
|---|---|
| `uv run doorman register app:doorman` | Sends the definition with the operator's one-time token (asked for, or `--token`, or `DOORMAN_REGISTRATION_TOKEN`) and writes `DOORMAN_CLIENT_SECRET` to `.env`, readable only by you. Refuses if `.env` already has a secret |
| `uv run doorman update app:doorman` | Sends the definition again, after you changed it |
| `uv run doorman invite app:doorman ana@example.com bo@example.com --role reader` | Invites people as the app ([Members](permissions.md#members)) |

The token comes from an operator: `uv run doorman issue-token notes` ([For operators](../operators.md)).

From code, the same:

```python
registration = await doorman.register(token)   # registration.client_secret: store it, never print it
await doorman.definition.update()              # send the code's definition
held = await doorman.definition.read()         # what doorman holds, as a Definition
same = await doorman.definition.matches()      # whether it is the code's
```

doorman never changes by itself: only `update` sends a new definition, so an old copy of the app cannot undo a newer
one. `async with doorman:` warns at start-up when the two differ. An update that takes away a role someone holds, or
a type an item has, is refused with 409.

## Settings

Anything not given to `Doorman(...)` is read from the environment, then from `.env` in the current folder.

| Variable | Default |
|---|---|
| `DOORMAN_URL` | `http://localhost:8000` |
| `DOORMAN_REALM_URL` | `http://localhost:8080/realms/doorman` |
| `DOORMAN_ISSUER` | What the realm publishes; set it when the app reaches Keycloak by another address than the browser does |
| `DOORMAN_CLIENT_ID` | The definition's name |
| `DOORMAN_CLIENT_SECRET` | None: `doorman register` writes it |
| `DOORMAN_REDIRECT_URI` | The definition's first `redirect_uris` entry |
