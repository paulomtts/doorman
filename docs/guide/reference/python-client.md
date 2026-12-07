# Python SDK

`doorman-client` is everything an app or an operator does with doorman: it writes no HTTP call, handles no token and
needs no web framework. Python 3.12 or later. Apps in other languages call doorman's HTTP API directly: its routes are
listed in [HTTP API](http-api.md) and at <http://localhost:8000/docs>.

| Call | Does |
|---|---|
| `Doorman(Definition(...))` | The app's way to doorman. Make one at start-up and share it |
| `doorman.sessions` | `start`, `finish`, `user`, `end`: [signing people in](../guide/sign-in.md) |
| `doorman.require(user, permission, id)` | Raises unless doorman allows it; `user` is a `Principal` or a person's token |
| `doorman.verify(token)` | A person's access token, checked: a `Principal` |
| `doorman.items` | `register`, `delete`, `grant`, `revoke`, `can`, `visible_to`, `grants`: [items](../guide/permissions.md) |
| `doorman.members` | `invite`, `add_role`, `remove_role`, `remove`, `list` |
| `doorman.definition` | `read`, `update`, `matches`: [the definition](../guide/definition.md) |
| `doorman.credits` | `create`, `take`, `give`, `charge`, `read`, `list`, `delete`: [named balances of credits](../guide/credits.md) |
| `doorman.jobs` | `send`: a job to one app or several, delivered to each by doorman ([jobs and events](../guide/jobs-and-events.md)) |
| `doorman.events` | `publish`, `subscribe`, `unsubscribe`, `subscriptions`: events delivered to each app subscribed |
| `doorman.deliveries` | `get`, `list`, `cancel` for the deliveries the app sent; `verify` for one doorman delivers to it |
| `doorman.logs.send(lines)` | Log lines from code; `JsonFormatter` formats `logging` as JSON |
| `doorman.health()` | Whether doorman is up; never raises |
| `Operator(...)` | `issue_token`, `disable`, `enable`, `renew_secret`: [for operators](../operators.md) |

## From synchronous code

Every method is async. From synchronous code, `asyncio.run` each call; one `Doorman` works across event loops:

```python
import asyncio

allowed = asyncio.run(doorman.items.can(user_id, "note:read", note_id))
```

## Errors

Every refusal is a `DoormanError` with `status` (`None` when nothing came back), `detail` (doorman's reason) and, for
402, 429 and 503, `retry_after`. Its named cases are `Unauthenticated` (401), `NoAccess` (403, not a member) and
`NotAllowed` (403, not allowed this). Show a `status` of `None` as 503, never as a refusal. No error, `repr` or log line
holds a secret, a password or a token.

- If Keycloak refuses the app's own secret (a wrong or renewed one), `sessions.finish` and `sessions.user` raise a
  plain `DoormanError` naming it, and keep the session: signing in again would not help.
- The app's token is fetched and renewed by itself. After an operator renews the secret or re-enables the app, the SDK
  fetches a new token and sends the call once more. Nothing else is retried: a call that timed out may have taken
  effect.
- Names and IDs go into URLs as one path segment each: `/`, `.` and `..` are a `ValueError`.

## Limits

doorman answers 429, with `retry_after`, past a rate, and 422 past a count of balances or subscriptions. Per app:

| What | Limit |
|---|---|
| Permission checks (a list of permissions, or a page of `visible_to`, counts as one) | 600 a minute |
| Changes (each entry of a list counts) | 600 a minute, at most 100 a call |
| `members.list`, `items.grants` | 10 a minute |
| Invitations | 200 a day; one address 3 a minute and 10 a day |
| Credits (each distinct name of a call counts; a page of `list` counts once) | 6,000 a minute, 12,000 from one address; at most 100 names a call; 1,000,000 balances an app |
| Sends (each app a job is sent to counts) and publishes (one each) | 600 a minute, 1,200 from one address; at most 100 apps a call |
| Subscribing and unsubscribing (each distinct event counts, as a change) | at most 100 events a call; 200 subscriptions an app, unused ones included |
| `deliveries.get` and `deliveries.cancel` with a list (each distinct ID counts, as a change) | at most 100 IDs a call |
| Deliveries waiting for one receiver | 1,000 from one sender, 10,000 in all: a send over it is refused, a subscriber over it is skipped by a publish |
| Log pushes | 300 a minute, 60 MiB of lines a minute |
| Registrations | 10 a minute from one address |

A request body over 256 KiB is refused with 413 (2 MiB for logs). A job's or an event's payload is at most 64 KiB once
encoded as compact UTF-8 JSON: over it, 413.

## Reference

::: doorman_client.Doorman

::: doorman_client.Definition

::: doorman_client.Branding

::: doorman_client.Endpoint

::: doorman_client.Accept

::: doorman_client.Sessions

::: doorman_client.Redirect

::: doorman_client.Store

::: doorman_client.Items

::: doorman_client.Permissions

::: doorman_client.Members

::: doorman_client.Definitions

::: doorman_client.Logs

::: doorman_client.Credits

::: doorman_client.Balance

::: doorman_client.Take

::: doorman_client.Never

::: doorman_client.Steady

::: doorman_client.Reset

::: doorman_client.Jobs

::: doorman_client.Sent

::: doorman_client.Spend

::: doorman_client.Events

::: doorman_client.Published

::: doorman_client.Subscription

::: doorman_client.Deliveries

::: doorman_client.DeliveryStatus

::: doorman_client.Delivery

::: doorman_client.Operator

::: doorman_client.Principal

::: doorman_client.Grant

::: doorman_client.Member

::: doorman_client.Registration

::: doorman_client.RegistrationToken

::: doorman_client.LogLine

::: doorman_client.JsonFormatter

::: doorman_client.DoormanError

::: doorman_client.Unauthenticated

::: doorman_client.NoAccess

::: doorman_client.NotAllowed
