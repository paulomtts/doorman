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
If any step fails, what was created is removed and the one-time token stays usable. Not when Keycloak made the
client but its answer was lost, or a clean-up fails: a leftover client keeps the name taken until an administrator
deletes it; nor when Postgres also fails to free the token: the operator issues a new one (`docs/guide/operators.md`, "If a
registration fails").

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
  that label, alongside this project's own, and labels the lines with the app's Compose project, service and container.
- **An app with its own stack, on this machine or another:** it runs its own Alloy and sends its lines to doorman,
  signed in as the app (see **Log intake for apps with their own stack** below). Its containers carry
  `doorman.push=<the app's client ID>`, not `doorman.logs=true`, so this machine's Alloy does not collect them too;
  each app's Alloy collects only its own client ID, so apps sharing a machine do not send each other's lines. Loki itself is
  never exposed; from another machine the push needs HTTPS, built with the server deployment.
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
- Database tables are created on first start by a numbered script (`m0001_initial`); Alembic is set up beside it with
  no revisions yet (see **Migrations** below).

## Closing gaps from the defensive review (owner-approved 2026-12-04)

- **Cut-off.** Each app has a cut-off time (epoch seconds). A token issued at or before it is refused: at, not only
  before, since a token fetched in the same second may belong to whoever held the credentials. A secret renewal sets
  it before waiting for the app's lock and again once Keycloak has answered, or failed to (it may have renewed and
  then timed out); enabling a disabled app sets it after Keycloak re-enables the client and before the app is marked
  enabled, and enabling an app that is not disabled leaves it. It never moves back. Saving a definition never
  changes it.
- **Nothing lands after a disable returns.** Every change re-reads the disabled flag while holding the app's lock
  (access changes through the app's catalog, definition updates in the apps module). Since the rule decisions below,
  it also re-reads the cut-off, so a change already waiting at a secret renewal no longer finishes after it; the
  procedure for a leaked secret is still disable, renew, enable. A change already holding the lock finishes; a
  disable or renewal that cannot get the lock answers 503 with its flag or cut-off already written, possibly while
  that change is still writing.
- **Leftover grants.** Removing `member` deletes the person's grants even when Keycloak no longer shows them as a
  member, or no longer has the account. Inviting someone who is not a member first deletes grants left from before.
  A stranger's removal still tells the app nothing.
- **Failed invitation.** If the setup mail cannot be sent, the roles this invitation added are taken back (not those
  held before) and the answer is "unavailable".
- **Cache.** A check that fetched a person's roles before a role change does not store that answer after it; a role
  change that fails part-way drops the stored answer.
- **Registration tokens name the app.** A token is issued for one valid, unreserved name and registers only that name;
  a token sent with another name is refused and stays unused.
- **Limits.** 200 invitations a day per app and 10 a day per app and inbox (case and `+tag` ignored, addresses kept
  only as digests), besides 3 a minute. Permission checks have their own 600 a minute per app and their own
  per-address counter; so do listings, at 10 a minute per app. The counts are cleared by window, found through an
  index on it. Windows are stored by their start in epoch seconds and only rows over two days old are
  cleared, so minute and day windows share one table. A 429 says in `Retry-After` when its window ends.
- **Listings.** `GET /members` and `GET /grants`, read-only and not paged in the API, for finding what a leaked
  credential left behind. Each is a snapshot. Grants are read from doorman's database at once. Members are read from
  Keycloak role by role (`member` and the roles the app declared), page by page, so nobody is dropped past the page
  size, but someone removed while it is read can shift a page and leave another person out of that listing; anyone
  holding a role without `member` is listed too.
- **Migrations.** Alembic is added without migration files: tables are still created on first start, and
  until production a schema change means updating the local database. The first revision is generated when going to
  production, and reconciled with the tables already created at start (`alembic stamp`). Alembic's `env.py` lives
  in `app/bootstrap/migrations/` (the profile lets `bootstrap/` import `alembic`, owner-approved 2026-12-04): it
  reads `DATABASE_URL`, takes its target metadata from `m0001_initial.TABLES`, and runs online or offline.
- Addresses with an apostrophe stay refused.

## Log intake for apps with their own stack (owner-approved 2026-12-04)

Replaces "Another machine" under **Logs from apps**: an app with its own stack, on this machine or another, runs its
own Alloy and sends its lines to doorman, signed in as the app. No username and password per machine.

- **Wire.** Alloy v1.22.0's `loki.write` (checked live) sends Loki's push protocol only: protobuf, snappy block
  compression, `Content-Encoding: snappy`, and gets its token with OAuth2 client credentials (client ID and secret
  in HTTP Basic) from the token URL. doorman takes exactly that at `POST /logs`, reads it with the standard library
  (`platform/snappy.py`, `platform/loki.py`, no new package) and writes Loki's JSON push to the unpublished Loki.
- **Who.** The same check as every other app call (`apps` module's gate), with its own counters: 300 pushes a minute
  per app and 600 a minute per address before the token is read, apart from checks and changes.
- **Under whose name.** One stream per app, `{app="<client ID>"}`, set from the token. Every other label is dropped
  but `service` and `container`, kept as structured metadata (plain names only), so a sender can neither pass for
  another app nor grow Loki's index. Their values are the sender's word and can equal a local container's names:
  only a stream selector (`{container=...}`, which pushed lines lack) or `{app=...}` tells this machine's lines
  apart. Sender metadata and `X-Scope-OrgID` are ignored; Loki's `discover_service_name` is off, so no label is made
  up from what a sender claims.
- **Bounds.** 2 MiB a body as sent and 2 MiB unpacked, the unpacked size refused from the block's header before
  anything is unpacked; a line at most 256,000 bytes and dated within the last hour or the next five minutes (Loki
  refuses lines an hour older than a stream's newest anyway); a stream's labels at most 4 KiB, refused before they
  are parsed; at most 1,000 streams and 50,000 lines a batch, counted as they are read (Alloy's 1 MiB of lines
  reaches 50,000 only with lines under 21 bytes on average). Each line is checked as it is read, so a bad batch stops
  at its first bad line. Any of these refuses the whole batch. Loki's tenant ingestion limit is raised to 16 MB/s;
  pushed logs share that one tenant with this machine's own. Each app may store 60 MiB a minute since the rule
  decisions below; sixteen apps at their full rate can still crowd this machine's own logs out (`docs/guide/operators.md`, "Not done
  yet").
- **Places.** A push takes a place before its body is read and holds it until Loki answers: eight in all, two per
  app (503 beyond), so pushes cannot hold every worker thread and one app cannot hold every place. Reading a body
  may take 10 seconds in all (408 beyond); the call to Loki times out after 10 seconds without progress (to
  connect, to send, or between parts of its answer). Checking the token and the counters before a place is taken is
  not bounded here.
- **Loki's answers.** Down, failing or over its limits (429): 503, and Alloy retries. Any other 4xx refuses the lines
  for good (for example a line over an hour older than the newest already stored for the app): 400, and Alloy drops
  them rather than retrying without end.
- Neither tokens nor lines are logged; Loki's answers are not logged either, since Loki repeats lines in them.
- `doorman-service` no longer has "full scope allowed": its tokens carry the six `realm-management` roles it holds,
  by explicit scope mappings, which Keycloak's admin API requires (checked: without them every admin call is 403).


## Rule decisions (owner-approved 2026-12-04)

Answers to the questions in `docs/rules/invariants.md`; that file and `docs/rules/decision-matrices.md` describe the
code as it now is.

- **Disable always wins.** Each app counts the disables asked for, in the same statement that marks it disabled. An
  enable remembers the count when it begins and marks the app enabled only if the count is unchanged (one
  conditional statement); otherwise it turns the Keycloak client off again if it had turned it on, and answers
  `{"enabled": false}`. A disable writes its flag again once Keycloak has answered.
- **Nothing admitted on an old token changes anything after a cut-off.** The gate hands the token's issue time on
  with the app. Every access change and a definition update check, holding the app's lock, that the app is enabled
  and the token is newer than the cut-off; a log push checks the same just before its lines go to Loki (a window as
  long as Loki's answer remains, accepted). This replaces the accepted case of a change waiting during a renewal.
- **An invitation to a non-member** removes every role of the app they still hold, as it removes item grants. If its
  mail fails, the roles it added are taken back, so a former non-member is left with none.
- **Daily invitation caps count only invitations that succeed**: counted before the invitation runs, given back if
  it fails or is refused by a cap. The three-a-minute cap still counts every attempt.
- **Log data**: 60 MiB a minute per app, counted as Loki counts (line and kept labels), on top of the request limit;
  beyond it 429 with `Retry-After`. Alloy retries a 429 on its own backoff and ignores `Retry-After` (checked live).
- **Several copies of doorman** may run later: no behaviour changes now; `docs/guide/operators.md` lists what is per process.
- **Role edits** stay as they are: an update may take a permission from a role people hold.
- **Assumed, not asked**: doorman's and Keycloak's clocks agree to the second; an invitation returns the user ID for
  any address.

## Item list, definition read-back, taken names (built 2026-12-04, not yet approved)

- **Item list.** `POST /check/list` with a person, a permission and a type answers the IDs of the app's registered
  items of that type on which `POST /check` would answer yes at that moment, a page at a time. It reaches the old
  anti-goal "Listing everything Ana can see" for one app, one type and one permission. It decides as check does, step
  by step: the app is known and enabled, the type and permission declared, the person read from the same 30-second
  answers, `member` held and the account enabled; otherwise an empty page, the same whether the account exists or not.
  Candidates come from doorman's record (which never shows less than OpenFGA holds): every registered item of the type
  for a person holding an app-wide role that includes the permission, otherwise the registered items they hold a grant
  of such a role on. Each candidate is then asked of OpenFGA exactly as a check asks it, by batch check (50 a call,
  OpenFGA's default), so a grant on record without effect is left out, and any item OpenFGA leaves unanswered fails the
  page (503) rather than shortening it. OpenFGA's ListObjects is not used: it is not paged, and stops silently at its
  result and time limits.
- **Pages.** Keyset pages in order of item ID (the database's own order, along the primary key or the new index
  `ix_grants_holder` on `(app_id, user_id, type, resource_id)`): `after` and `limit` (1 to 100, default 100), answered
  with `next`, null on the last page. A page reads at most `limit + 1` IDs and asks OpenFGA about at most `limit`
  items, so a call's cost is bounded; it is counted as one check (600 a minute per app, with checks).
- **Definition read-back.** `GET /apps/self`, with the app's own token, answers the definition as last registered or
  updated successfully, in the shape it is sent; refused (401) to a disabled app or a token from before the cut-off,
  like an update. Counted with the app's other requests. It takes no lock.
- **Taken names.** No registration token is issued for a name doorman already has as an app (409, "That app name is
  already taken."). Registration still refuses a taken name by itself, for a name taken after its token was issued or
  held only by a leftover Keycloak client, which issuing does not look for.
