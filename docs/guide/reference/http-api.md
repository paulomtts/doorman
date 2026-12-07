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
[Your app's definition](../guide/definition.md); `branding.logo` is a `data:` URI. Endpoints, jobs and events are
written as objects:

```json
"endpoints": {"jobs": {"url": "https://billing.example.com/hooks/jobs", "pace": null}},
"accepts": {"refund": {"endpoint": "jobs", "from_apps": ["shop"]}},
"publishes": {"invoice-paid": ["crm"]}
```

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
| `PUT /credits` `{names, capacity, refill?, start?}` | Makes up to 100 balances, or sets the settings of those that exist. `refill` is `{"mode": "never"}`, `{"mode": "steady", "amount", "per"}`, or `{"mode": "daily"}`, `"weekly"` or `"monthly"` ([Credits](../guide/credits.md)) |
| `POST /credits/take` `{amounts, key?}` | `amounts` is `{name: amount}`, up to 100. `{"ok", "left": {name: amount}, "retry_after"}`: all taken, or none |
| `POST /credits/give` / `charge` `{amounts, key?}` | Adds (never above the capacity) or subtracts (below zero if need be). `{"left": {name: amount}}` |
| `POST /credits/read` `{names}` | `{"balances": [{name, amount, capacity, refill}]}`, in the order named |
| `GET /credits?prefix=&after=` | 100 balances a page, in name order: `{"balances": [...], "next": "…" or null}` |
| `POST /credits/delete` `{names}` | Removes each balance named; a missing one is passed over |
| `POST /jobs` `{to, name, payload, max_wait?, spend?, key?}` | One job for each app in `to` (one or up to 100): `{"ids": {app: id}, "charged": {name: amount}}` ([Jobs and events](../guide/jobs-and-events.md)) |
| `POST /events/{event}` `{payload, max_wait?, spend?, key?}` | Publishes the app's own event: `{"id", "copies", "skipped", "charged"}` |
| `PUT /subscriptions` `{events, endpoint}` | Subscribes to up to 100 events, each `<publisher>.<event>`, at one of the app's endpoints |
| `POST /subscriptions/remove` `{events}` | Ends up to 100 subscriptions |
| `GET /subscriptions` | `{"subscriptions": [{event, endpoint}]}` |
| `GET /deliveries/{id}` | One delivery the app sent: `id`, `kind`, `to`, `name`, `status`, `attempts`, `http_status`, `publication` |
| `POST /deliveries/read` `{ids}` | Up to 100 of them: `{"deliveries": [...]}`, in the order named |
| `GET /deliveries?status=&publication=&after=` | What the app sent, 100 a page, in ID order: `{"deliveries": [...], "next": "…" or null}`. With `publication=`, an event's copies, each with the subscriber it went to in `to` |
| `POST /deliveries/cancel` `{ids}` | Cancels each that is still `pending`: `{"cancelled": [ids]}` |

Credits, jobs and events also answer 404 for a balance the app does not hold (take, give, charge, read), for an app
that does not exist or does not accept the job from the sender, for an event the app may not hear, and for reading a
delivery it did not send; 402 when a balance in `spend` is short, with `Retry-After` when it will refill; 413 for a
payload over 64 KiB; 422 for an event the publisher does not list, an endpoint the app does not declare, or a value
out of range; 429 when the receiver has too many deliveries waiting.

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

### Deliveries to your app

doorman delivers a job or an event's copy as one `POST` to the endpoint, with `Content-Type: application/json`:

```text
Authorization: Bearer <a callback token>
{"id": "…", "kind": "job", "sender": "shop", "name": "refund", "payload": {…}, "attempt": 1}
```

`kind` is `job` or `event`; for an event, `sender` is the publisher and `name` the event. Answer any 2xx within 10
seconds. **Check the token** as [Jobs and events](../guide/jobs-and-events.md#security) says (six checks), and answer
401 to anything that fails them. The body is not signed.

## Limits

Per app, each counted apart: 600 requests a minute; 600 permission checks a minute (each page of `/check/list` is one);
10 listings a minute; 300 log pushes and 60 MiB of log data a minute; 200 invitations a day; one address invited 3
times a minute and 10 times a day (case and a `+tag` ignored).

Each client address has its own counters too: 1,200 a minute each for checks, listings and the rest, and 600 a minute
for log pushes. Registrations are limited to 10 a minute from one address.

Credits, and jobs with events, are counted apart from all of these:

| What | Per app | Per client address |
|---|---|---|
| Credit calls (each distinct balance named counts; a page of `GET /credits` counts once) | 6,000 a minute | 12,000 a minute |
| Sends (each app in `to` counts) and publishes (one each) | 600 a minute | 1,200 a minute |

Subscribing and unsubscribing count once for each distinct event, and `POST /deliveries/read` and
`/deliveries/cancel` once for each distinct ID, against the app's 600 requests a minute and the address's 1,200;
`GET /deliveries`, `GET /deliveries/{id}` and `GET /subscriptions` count there too, once each. Credit calls, and
reading, listing and cancelling deliveries and listing subscriptions, are checked when the request arrives only: one
that arrived just before a disable or a secret renewal may still be done just after. A send, a publish, a
subscription and an unsubscription read the app again just before they write.

| Jobs, events and credits | Limit |
|---|---|
| A payload | 64 KiB once encoded as compact UTF-8 JSON; over it, 413 |
| `max_wait` | 1 to 604,800 seconds (7 days); 7 days when left out |
| A `key` | 1 to 100 characters, remembered for 24 hours |
| Waiting for one receiver | 1,000 from one sender, 10,000 in all: a send over it is refused (429), a subscriber over it is skipped by a publish |
| Apps in one send, IDs, events or balances in one call, balances in one `spend` | 100 |
| Subscriptions | 200 an app, unused ones included (422 past it) |
| Balances | 1,000,000 an app (422 past it); a name 1 to 200 characters; a capacity 1 to 1,000,000,000,000 |
| Attempts | 6, retried after 10 seconds, 1 minute, 5 minutes, 30 minutes and 2 hours; each 10 seconds for the call, after at most 3 to look the name up |
| In flight | 4 attempts at a time to one receiver; 20 per dispatcher process |
| Kept | A payload until its delivery is final (`delivered`, `failed`, `expired` or `cancelled`); the delivery until 30 days after, an event's copy until every copy of its publish has been final for 30 days |

- Over a limit, the answer is 429, with `Retry-After` saying when the window (a minute, or the UTC day) ends.
- A call with lists counts once for each change, against the app's and the address's counters, and each address it
  invites against every invitation count. Over a limit, the whole call is refused and nothing it would have added is
  kept.
- The 3-a-minute count takes every attempt. The daily caps keep only invitations that succeed: each is counted before
  it runs, so several at once cannot pass a cap together, and given back if it fails or is refused by a cap. An
  invitation cut short by doorman's process dying stays counted.
- A request body over 256 KiB is refused with 413 before it is read further or its token checked, whether it declares
  its length or comes in chunks; `POST /logs` has its own 2 MiB cap.
