# Design Document

> What are we proposing to build, and how will the pieces fit together?

## Proposal

One shared setup that gives every app sign-in, roles and per-item access control. Keycloak signs people in and holds
accounts and app roles. OpenFGA answers permission questions about items. `doorman`, a small service of ours, is the
only thing apps manage either of them through, so an app can touch only what is its own. A Python SDK
(`doorman-client`) wraps every doorman route. This describes what is built; the queue and credits are approved and not
built ([design](../superpowers/specs/2026-12-05-queue-and-credits-design.md)).

## Components and how they fit

```mermaid
flowchart LR
  person[Browser] -->|sign in| kc[Keycloak]
  app[App backend + SDK] -->|tokens| kc
  app -->|manage, check, push logs| dm[doorman]
  op[Operator] -->|SDK or API| dm
  dm --> kc
  dm --> fga[OpenFGA]
  dm --> pg[(Postgres)]
  dm --> loki[Loki]
  alloy[Alloy] --> loki
  grafana[Grafana] --> loki
```

- Keycloak 26.8.2: accounts, sign-in pages (one shared theme), members-only sign-in step, app roles, tokens, emails.
- doorman (FastAPI, Python 3.15): registration, operator actions, invitations, roles, items, grants, checks, log
  intake. Three modules: [apps](artifacts/modules/apps.md), [access](artifacts/modules/access.md),
  [logs](artifacts/modules/logs.md).
- OpenFGA 1.23.0: one store per app. Not published; takes a pre-shared key.
- Postgres 18: one server, separate databases for Keycloak, OpenFGA and doorman.
- Loki, Alloy, Grafana: logs. Grafana signs in through Keycloak. Loki is not published.
- Mailpit: catches email locally.
- `clients/python`: the SDK and the `doorman` command. Async, Python 3.12+, no web framework.
- `examples/notes`: a one-file app that uses the SDK.

All of it runs from `compose.yaml`, on this machine, over plain HTTP.

## Key flows

Register an app:

1. The operator asks for a token for one name.
2. The app sends the token and its definition.
3. doorman makes a Keycloak client with its roles and an OpenFGA store, and returns the client secret once. A failure
   removes what was made and frees the token (exceptions: INV-06).

Invite and sign in:

1. The app invites an email address. doorman finds or creates the account, gives `member` and any roles, and has
   Keycloak mail a setup link if the account was never set up.
2. The app sends the person to Keycloak (SDK `sessions.start`). Keycloak shows the app's branding and refuses
   non-members.
3. The app finishes the sign-in (SDK `sessions.finish`) and checks the token: signature, issuer, expiry, audience,
   `azp`, `member`.

Check a permission:

1. The app sends person, permission and item with its own token.
2. doorman reads the person's app-wide roles from Keycloak (cached up to 30 seconds).
3. It asks OpenFGA, passing those roles with the question. Any failure is not a yes.

Change anything:

1. The gate checks the address limit, the token, that the app is enabled and the token newer than its cut-off, and the
   app's limit.
2. The change takes the app's lock and checks enabled and cut-off again.
3. doorman records a grant before it takes effect in OpenFGA, and removes it from OpenFGA before forgetting it.

Cut an app off:

1. Disable, or renew the secret. doorman refuses the old tokens at once.
2. Tokens already issued still pass an app's own local check until they expire (5 minutes).

Push logs:

1. The app's own Alloy sends Loki's push protocol to `POST /logs` with the app's token.
2. doorman checks bounds and limits, looks at the app again, and writes to Loki under `{app="<name>"}`.

## Alternatives considered

Each decision has a record in [adrs/](adrs/). The large ones:

- Building sign-in ourselves, or Ory Hydra with our own accounts: ADR 0003.
- Apps serving their own sign-in screens: ADR 0022, replaced by ADR 0024.
- One Keycloak theme per app: ADR 0024.
- Logs through the SDK or doorman instead of stdout: ADR 0010 and ADR 0018.

## Open questions

- Open holes in [proposed.md](../rules/proposed.md): H-6 to H-9.
- No app has a storage limit in the delivery queue or credits: records kept 30 days and credit keys kept 24 hours grow
  with an app's calls, up to its rate limits. Accepted for now (owner, 2026-12-07); a limit comes later.
- Server deployment is not designed beyond the outline in ADR 0011 and "Not done yet" in the
  [operators guide](../guide/operators.md).
