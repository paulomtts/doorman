# Doorman: sign-in and access control for our apps

Status: approved. Date: 2026-12-03.

## Intent

Our apps should never build logins, roles or access control again. They get them from one shared setup: Keycloak for
sign-in, and a small service of ours (`doorman`) for onboarding apps and for access to individual items. Traffic is
expected to be low; simplicity matters more than scale.

## Goals

- One account and password per person across all apps, with single sign-on.
- Each app has its own roles. A role in one app means nothing in another.
- Apps register themselves with a one-time token and get their own credentials, so one can be cut off alone.
- Only registered apps can use `doorman`. An app can only see and change what is its own.
- Apps can grant a person a role on an individual item and ask "can Ana `invoice:edit` on `invoice:123`?".
- Invitation only, at first.
- Python apps get token verification and permission checks from a package, not from code they write themselves.
- Apps' logs can be read in the same Grafana, whether they run on this machine or another.

## Not in the first version

- Apps uploading branding. An administrator installs each app's Keycloak theme.
- Open sign-up.
- Resource hierarchies (parent/child) and user groups.
- Listing "everything Ana can see".
- Deleting an app, audit screens, high availability.

## Anti-goals

- Writing our own password handling, token issuing or OpenID Connect.
- Apps holding Keycloak or OpenFGA admin credentials.
- Any app being able to read or change another app's roles, resources or grants.

## Approaches considered

| Approach | Trade-off | Verdict |
|---|---|---|
| All our own (FastAPI, with Authlib for the protocol) | Full control; we own security-critical code, and Authlib's documented server support is for Flask, not FastAPI | Rejected |
| Ory Hydra for the protocol, ours for accounts and roles | Less protocol code; we still build accounts, login pages and emails | Rejected |
| Keycloak plus OpenFGA, with a small service of ours | Least code; app-uploaded branding and per-app sign-up don't come for free | **Chosen** |

## Shape

```
browser ── HTTPS ──► Caddy ──► Keycloak              sign-in, accounts, app roles, tokens, emails
app backend ───────► Caddy ──► Keycloak              tokens
app backend ───────► Caddy ──► doorman (FastAPI) ──┬──► Keycloak admin API
                                                ├──► OpenFGA     grants on items
                                                └──► Postgres    doorman's own data
```

One Postgres server with three separate databases: `keycloak`, `openfga`, `doorman`. OpenFGA is not reachable from
outside the private network and accepts only `doorman`, using a pre-shared key. No nginx. gRPC and queues are not needed.

## Who does what

| Concern | Owner |
|---|---|
| Passwords, sessions, single sign-on, password reset, brute-force protection | Keycloak |
| Signing keys and tokens (RSA) | Keycloak |
| Which app roles a person holds | Keycloak (client roles) |
| Which permissions each role includes, and grants on items | OpenFGA |
| App registration, invitations, role assignment, resources, permission checks | `doorman` |

`doorman` exists for the last row because letting apps call Keycloak's admin API directly would let one app change
another's users or roles.

## Flows

**Register an app.** An operator (a Keycloak user with the realm role `doorman-admin`, signed in through a dedicated
operator client; `doorman` requires both) asks `doorman` for a one-time token.
The token expires after 24 hours (builder may make this a setting) and only its hash is stored. The app sends it with:
its name, redirect URIs, an optional home URL, resource types, and roles with their permissions. For example:

```json
{
  "name": "billing",
  "redirect_uris": ["https://billing.example.com/callback"],
  "resource_types": {"invoice": ["view", "edit"]},
  "roles": {"viewer": ["invoice:view"], "editor": ["invoice:view", "invoice:edit"]}
}
```

`doorman` creates a confidential Keycloak client (authorization code with PKCE, plus client credentials), its client
roles, and its own OpenFGA store with a model built from the types and roles. The client is set up as follows:

- **"Full scope allowed" is off.** It is on by default, and would put a person's roles in other apps, including
  `doorman-admin`, into this app's tokens.
- Access tokens carry the app's own client ID and `doorman-api` as audience, and the person's roles for this app only.
- Every app has a built-in role, `member`, with no permissions.

It returns the client ID and secret
once. Redirect URIs must be HTTPS without wildcards; `http://localhost` is allowed in development only.
If any step fails, what was created is removed and the one-time token stays usable.

**Update an app.** The app calls with its own credentials and the same body. Existing users, resources and grants are
kept, and so is its login theme. Removing a role or resource type that is still in use is refused.

**App calls `doorman`.** It gets a client credentials token from Keycloak. `doorman` verifies signature, issuer, expiry and
audience (`doorman-api`), and identifies the app from the token, never from the request body or path. A person's token
for the app has the same audience and client, so `doorman` also requires the token to belong to the client's own service
account. A token from a signed-in person is refused.

**Invite a person.** The app sends an email address and, optionally, roles. `member` is always added. If no account
exists, `doorman` creates one and Keycloak emails a link to set a password and verify the address, valid for 3 days; after
that step the person is sent to the app's home URL, if it gave one. Inviting someone who never completed that step sends
the email again. For an active account only the roles are added, and the app cannot change anything else about it. The
app gets back the user ID (the `sub` in tokens). "Forgot password" is switched on in the realm.

**Roles and removal.** Apps add and remove their own roles for a person. Removing `member` removes the person from the
app: all its roles and all its grants on items. The account itself stays.

**Sign in.** The app redirects to Keycloak using a standard OpenID Connect library. Keycloak lets any account sign in to
any app, so **each app must verify the access token** (signature, issuer, expiry, its own ID in the audience) **and
refuse it if it has no role for that app**. Invited people always have at least `member`. This check, in the app, is
what enforces "invite only". Python apps get it from the client package below; other apps implement it themselves.

**Resources and grants.** The app registers a resource (type and ID), then grants a user a role on it. Unknown types,
roles or resources are rejected, and so are grants to people who are not members. Deleting a resource removes its
grants. `doorman` keeps its own record of grants, so it can tell whether a role or type is still in use.

**Check.** The app sends user ID, permission and resource. The answer is yes if the user holds an app-wide role that
includes the permission, or a role on that resource that does. `doorman` reads app-wide roles from Keycloak, caching them
briefly (30 seconds), and passes them to OpenFGA with the question. So a role change takes effect within that time in
checks, and at the next token refresh inside tokens. A disabled account or a non-member gets "no". If Keycloak or
OpenFGA is unreachable, the check fails closed.

**Cut off.** Operators can disable or re-enable an app and replace its secret (also the way to recover a lost one).
Disabling stops sign-in and new tokens, and `doorman` refuses the app at once. Apps that verify tokens locally keep
accepting those already issued until they expire, so access tokens are short-lived (5 minutes). A person is disabled
by an administrator in Keycloak.

## Python client package

A small package that apps install. It does three things:

1. Verifies an access token as described under **Sign in**, using Keycloak's public keys (cached, refreshed when an
   unknown key appears).
2. Refuses a token with no role for the app. This is on by default and has no switch to turn it off.
3. Asks `doorman` for a permission check, getting and renewing the app's client credentials token itself. Any error or
   timeout counts as "no".

The app configures it with the Keycloak realm URL, the `doorman` URL, its client ID and its secret. It includes a FastAPI
dependency as an optional extra; the core does not need FastAPI.

It lives in this repository as its own `uv` package outside `app/`, with its own tests, and is installed from git. It
imports nothing from the service. It supports Python 3.12 and later, since apps need not be on 3.15, and is async.

It also offers an optional log formatter for Python's `logging`: one JSON object per line on stdout, with the app's
name and, after a token is verified, the user ID. It never sends logs anywhere and never includes tokens or secrets.

It does not run the sign-in redirect (apps use a standard OpenID Connect library) and does not cover registration,
invitations or grants in this version.

## Stack and code

- Python 3.15, FastAPI, SQLModel, Postgres, Alembic. Keycloak 26 and OpenFGA in Docker Compose.
- A copy of the `xarch` `web` profile, edited: drop `web/i18n/` and `web/ui/`; let `platform/` use the libraries its
  clients need (token verification, HTTP). The maintainer approves the profile change.
- Modules: `apps` (registration), `members` (invitations, app roles), `access` (resources, grants, checks).
- Talk to Keycloak and OpenFGA over HTTP from `platform/`, behind ports, so tests use fakes.
- Rate limiting: a port with a Postgres implementation, applied to `doorman`'s endpoints, per app, and per client address
  for registration. Logins are covered by Keycloak's brute-force protection, which must be switched on.
- `doorman`'s Keycloak service account gets only the realm-management roles it needs. It is still powerful (it can manage
  users and clients), so its secret is protected accordingly and never logged.
- Logs go to stdout as JSON for the existing Alloy, Loki and Grafana. No secrets or tokens in logs.

## Logs from apps

Apps print to stdout and Alloy ships the lines to Loki. Logs do not pass through `doorman` or the client package, so this
works in any language and a noisy app cannot slow permission checks.

- **Same machine, in Docker:** the app's container carries the label `doorman.logs=true`. Alloy collects containers with
  that label, alongside this project's own, and labels the lines with the app's Compose project and service.
- **Another machine:** that machine runs Alloy and pushes to Loki over HTTPS, through Caddy, with a separate username
  and password per machine. Loki is never exposed without this. This round documents an example Alloy config; the
  protected endpoint is built with the server deployment.
- Anyone who can use this Grafana can read every app's logs. Per-app access to logs is not provided.

## Running it

- **Local:** extend the existing `compose.yaml` with OpenFGA, `doorman` and a mail catcher. Plain HTTP, ports bound to
  this machine. The existing Postgres volume only has the `keycloak` database, so adding the others needs either a
  one-off step or a volume reset.
- **Server:** Caddy terminates HTTPS; Keycloak runs in production mode; services trust forwarded headers only from the
  proxy; the Keycloak admin console is not public; the databases are backed up. Email goes through an SMTP provider
  (Resend offers SMTP). A private network needs Caddy's internal certificate, trusted by every caller.
- **This piece of work delivers the local version only.** Server deployment is separate work after it.

## Order of work

The first step is the maintainer's approval of the edited `xarch` profile.

## Verification

- Use-case tests per the project's testing rules, with fakes for Keycloak and OpenFGA.
- A container labelled `doorman.logs=true`, outside this project, shows up in Loki.
- Client package tests: expired, wrongly signed, wrong-audience and no-role tokens are all refused, and an
  unreachable `doorman` means "no".
- An end-to-end run against the Compose stack, using the client package: register two apps, invite one person to
  both, grant on an item, check, and confirm that neither app can reach the other's data. Confirm that one app's
  token carries no roles from the other, and that a signed-in person's token cannot call `doorman`.

## Left to the builder

Endpoint paths and payload shapes, the OpenFGA model encoding, table layout, rate limit numbers, error format.

## Changes made while building (2026-12-04, not yet approved)

Found by the end-to-end run and the audits. Each is in the code; some are checked only by `deploy/e2e.py`.

- Apps check more than "has a role": the token's `azp` must be the app itself, and the person must hold `member`.
  Without the first, a token issued to another client was accepted; without the second, a race could leave a
  removed person with a leftover role.
- Only an administrator can change an account's e-mail address. People could otherwise take an address that was
  invited later.
- Every change to an app or its permissions holds a lock for that app (Postgres advisory lock). Concurrent calls
  could undo a disable or a secret renewal, or bring back removed grants.
- Each app can invite one address three times a minute.
- At most ten changes may wait for one app's lock; more are refused as unavailable. Disabling an app takes effect
  in doorman at once, without waiting.
- A resource type may have 10 actions, and an app's roles 400 permissions all together (the permission store has a
  size limit).
- Addresses with an apostrophe are refused: Keycloak does not accept it in a sign-in name.
- Keycloak 26.8.2: `doorman-service` needs the `kc-admin-api` scope, and the realm allows client administrators
  exactly one mapper type, the audience mapper (instead of giving doorman realm administration).
- `doorman-operator` and `grafana` no longer have "full scope allowed".
- Database tables are created with a numbered script, not Alembic.
