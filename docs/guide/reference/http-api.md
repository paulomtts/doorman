# HTTP API

The [Python SDK](python-client.md) makes every one of these calls for you. An app in another language calls them
directly; each route and its body are also listed at <http://localhost:8000/docs>.

## Register

An operator gets a one-time token for the app's name ([For operators](../operators.md#let-an-app-in)). By hand:

```sh
read -rsp 'demo password: ' PASSWORD
OPERATOR=$(curl -s http://localhost:8080/realms/doorman/protocol/openid-connect/token -d grant_type=password \
  -d client_id=doorman-operator -d username=demo --data-urlencode "password=$PASSWORD" | jq -r .access_token)
TOKEN=$(curl -s -X POST http://localhost:8000/registration-tokens -H "Authorization: Bearer $OPERATOR" \
  -H 'Content-Type: application/json' -d '{"name": "billing"}' | jq -r .token)
```

The app registers itself with it:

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

The answer holds `client_id` and `client_secret`. **The secret is shown once.** The fields follow
[Your app's definition](../guide/definition.md); `branding.logo` is a `data:` URI.

## Sign in and verify

The app signs people in with OpenID Connect (authorization code with PKCE) against
`http://localhost:8080/realms/doorman`, and calls doorman with its own client-credentials token.

**Every app must verify a person's access token**: signature, issuer, expiry, audience its own client ID, `azp` its
own client ID, and the `member` role among its client roles. The last one is what makes the app invite-only. The SDK
does all of it ([Sign people in](../guide/sign-in.md)).

## Calls

All with the app's own token; a person's token is refused.

| Call | Does |
|---|---|
| `POST /invitations` `{email, roles}` | Adds a person (always as `member`); emails a setup link to a new account. Returns `user_id`, for any address. `email` may be a list of up to 100: returns `{"user_ids": {email: user_id}}` |
| `PUT` / `DELETE /users/{user_id}/roles/{role}` | An app-wide role. Deleting `member` removes the person from the app, grants included |
| `PUT` / `DELETE /resources/{type}/{id}` | Registers or deletes an item. Deleting removes its grants |
| `PUT` / `DELETE /resources/{type}/{id}/grants/{user_id}/{role}` | A role on one item, for a member |
| `POST /resources/{type}/register` `{ids, owner?, role?}` | Registers up to 100 items; with `owner` and `role`, grants that role on each item that is new, has no grants yet, or on which the owner already holds it: otherwise 409 and nothing changes |
| `POST /resources/{type}/delete` `{ids}` | Deletes up to 100 items with their grants: all, or on a failure none |
| `POST /resources/{type}/{id}/grant` / `revoke` `{user_ids, roles}` | Every role to (or from) every person on one item, at most 100 pairs |
| `POST /users/{user_id}/roles/add` / `remove` `{roles}` | Up to 100 app-wide roles at once |
| `POST /members/remove` `{user_ids}` | Removes up to 100 people, each as deleting their `member` role does |
| `POST /check` `{user_id, permission, resource_type, resource_id}` | `{"allowed": true}` or `false`. `permission` may be a list of 1 to 20 different permissions of the item's type: `{"allowed": {permission: bool}}`, counted as one check |
| `POST /check/list` `{user_id, permission, resource_type, after?, limit?}` | The IDs of registered items of that type on which `/check` would answer `true`, a page at a time: `{"resource_ids": [...], "next": "…" or null}` |
| `GET /members` | Everyone holding one of the app's roles, `member` or not: `user_id`, `email` (`null` for an account with none), `roles` |
| `GET /grants` | Every grant on the app's items: `resource_type`, `resource_id`, `user_id`, `role` |
| `GET /apps/self` / `PUT /apps/self` | The definition as last registered or updated; changing it. Removing something in use is refused |
| `POST /logs` | Log lines from the app's own Alloy ([Logs](../guide/logs.md)) |

Operators only: `POST /registration-tokens` `{name}`, `POST /apps/{app}/disable`, `/enable`, `/secret`.

An item must be registered before it can be checked or granted on.

### Calls with lists

A call with lists does what the single calls would, one by one, with the same refusals, in one request. Every entry is
checked first: one that would be refused refuses the call, and nothing changes. A call makes at most 100 changes;
duplicates count once.

Grants, invitations and removals take the app's lock for one person or address at a time, and registering for one
item at a time. Deleting a list holds it for the whole list, so a failure leaves every item in place; a very large
delete can make the app's other changes wait. If Keycloak, OpenFGA or the mail fails part-way, the answer (503, or 422
for a refusal that came part-way, such as a disable) says "The call stopped part-way: some of its changes may have been
made". Every list call is safe to send again.

### Listings

`GET /members` and `GET /grants` are read-only and not paged: they are for finding what a leaked credential left
behind. Each is a snapshot. `GET /grants` reads the database at once; `GET /members` reads Keycloak role by role, page
by page, so someone removed meanwhile can shift a page and leave another person out (list again to be sure).

### Which items can this person see

`POST /check/list` lists an item exactly when `/check` would answer `true` for it at that moment, through an app-wide
role or a grant, using the same answers about the person, kept up to 30 seconds. A non-member, a disabled account or
an unknown ID gets an empty page with `next` null. An undeclared type or permission, or a disabled app, is refused as
`/check` refuses it (422).

Items come in order of their IDs, at most `limit` (1 to 100, 100 by default) a page. Send `next` back as `after` until
`next` is null: a page may hold fewer items than asked for, even none, and still name a `next`. Each page is read when
asked for, so an item added meanwhile shows on a later page if its ID comes after the last one read. A page asks
OpenFGA about its own items only (in batches of 50), and reads at most one more ID than it holds.

## Limits

Per app, each counted apart: 600 requests a minute; 600 permission checks a minute (each page of `/check/list` is one);
10 listings a minute; 300 log pushes and 60 MiB of log data a minute; 200 invitations a day; one address invited 3
times a minute and 10 times a day (case and a `+tag` ignored).

Each client address has its own counters too: 1,200 a minute each for checks, listings and the rest, and 600 a minute
for log pushes. Registrations are limited to 10 a minute from one address.

- Over a limit, the answer is 429, with `Retry-After` saying when the window (a minute, or the UTC day) ends.
- A call with lists counts once for each change, against the app's and the address's counters, and each address it
  invites against every invitation count. Over a limit, the whole call is refused and nothing it would have added is
  kept.
- The 3-a-minute count takes every attempt. The daily caps keep only invitations that succeed: each is counted before
  it runs, so several at once cannot pass a cap together, and given back if it fails or is refused by a cap. An
  invitation cut short by doorman's process dying stays counted.
- A request body over 256 KiB is refused with 413 before it is read further or its token checked, whether it declares
  its length or comes in chunks; `POST /logs` has its own 2 MiB cap.
