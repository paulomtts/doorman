# doorman

Sign-in and access control for our apps, so no app builds them again.

doorman is a shared service. Your app sends people to it to sign in, and asks it one question before it acts: **may
this person do this to this item?** Accounts, passwords, invitations, roles and who was given what live in doorman;
your app keeps only its own data. You use it through a Python SDK, `doorman-client`, with any framework or none:

```python
from doorman_client import Definition, Doorman

doorman = Doorman(Definition(
    name="notes",
    redirect_uris=["http://localhost:9100/callback"],
    resources={"note": ["read", "share", "delete"]},
    roles={"owner": ["note:read", "note:share", "note:delete"], "reader": ["note:read"]},
))

start = await doorman.sessions.start()                # send the browser to start.url: the sign-in page
user = await doorman.sessions.user(method, headers)   # then, on every request: who is signed in
await doorman.items.register("note", note_id, owner=user, role="owner")
await doorman.require(user, "note:share", note_id)    # raises unless doorman says yes
reader = await doorman.members.invite("ana@example.com")
await doorman.items.grant("note", note_id, reader, "reader")
```

## Features

- **Sign-in** - Keycloak's sign-in, password and reset pages, with your app's title and colour; no OAuth code in your app
- **Members only** - Only people you invite can sign in to your app; a new account is emailed a link to set its password
- **Permissions** - Declare what you protect and which roles may do what, then ask `can` or `require`
- **Grants on one item** - Share one note with one person, without giving them anything else
- **Logs** - Your app's lines, sent by your own Alloy, show in the shared Grafana under your app's name
- **Credits** - Named balances that refill over time; take some before an action, give them back or charge after
- **Jobs and events** - Send a job to your app or another, or publish an event subscribed apps receive; doorman posts each to the receiver and retries

## Who does what

| Who | Does | With |
|---|---|---|
| **Operator** (runs doorman; locally, you, as `demo`) | Starts the stack, issues each new app a one-time registration token, disables an app, renews its secret | `docker compose`, `doorman issue-token`, [`Operator`](operators.md) |
| **App developer** | Describes the app, registers it once, invites people, signs them in, asks before acting | `Definition`, `doorman register`, `doorman invite`, the SDK |

```mermaid
flowchart LR
    Person["Person in a browser"] -->|signs in| Keycloak
    Person -->|uses| App["Your app + doorman-client"]
    App -->|"sign-in, can?, items, invitations, credits, jobs"| doorman
    doorman -.->|"jobs and events, by webhook"| App
    App -.->|logs, through its own Alloy| doorman
    doorman --> Keycloak
    doorman --> OpenFGA["OpenFGA: who may do what"]
    doorman --> Loki["Loki and Grafana: logs"]
```

Apart from doorman and your app, each box is an open-source project the stack runs: [What doorman is built on](built-on.md) says what each
one does, which ones you touch, and their versions and licences.

## Addresses on the local stack

| What | Address |
|---|---|
| doorman (its API docs at `/docs`) | <http://localhost:8000> |
| Keycloak | <http://localhost:8080> |
| Grafana (logs) | <http://localhost:3000> |
| Mailpit (every email the stack sends) | <http://localhost:8025> |

!!! note "Local only for now"
    There is no server deployment yet: plain HTTP, Keycloak in development mode, a test mail catcher.

## Next Steps

- [What doorman is built on](built-on.md) - Keycloak, OpenFGA, PostgreSQL, Loki, Grafana, Alloy and Mailpit, and why
- [Build an App](getting-started/build-an-app.md) - From an empty folder to a signed-in person, then notes, sharing and logs (start here)
- [Your app's definition](guide/definition.md) - Names, roles, branding, settings, and changing them later
- [Sign people in](guide/sign-in.md) - The session calls, production settings, several processes
- [Items, permissions and members](guide/permissions.md) - Every call, one value or a list
- [Logs](guide/logs.md) - JSON lines, your own Alloy, Grafana
- [Credits](guide/credits.md) - Balances, refill, keys and limits
- [Jobs and events](guide/jobs-and-events.md) - Sending, publishing, receiving, retries, paying and security
- [For operators](operators.md) - The stack, the dispatcher, registration tokens, disabling apps, renewing secrets
- [Python SDK](reference/python-client.md) - Errors, limits, and every class
- [HTTP API](reference/http-api.md) - Every route, for apps in other languages
