# Jobs and events

An app sends a **job** to itself or to another app, or publishes an **event** that subscribed apps receive. doorman
keeps each one in the receiver's queue and posts it to the receiver's endpoint, trying again for a while when the
receiver does not answer. doorman runs nothing: once the receiver has answered, the work is the receiver's business.

```text
sender ──jobs.send / events.publish──> doorman (the queue) ──POST, with a callback token──> receiver's endpoint
```

## 1. Declare endpoints, jobs and events

Three optional parts of your [definition](definition.md), sent with `doorman update` like the rest:

```python
from doorman_client import Accept, Definition, Endpoint

Definition(
    name="shop",
    ...,
    endpoints={"jobs": "https://shop.example.com/hooks/jobs",
               "billing": Endpoint("https://shop.example.com/hooks/billing", pace="hooks")},
    accepts={"print-label": "jobs",                                # from shop itself only
             "refund": Accept("billing", from_apps=["billing"])},  # from shop and from the app billing
    publishes={"order-shipped": ["crm", "billing"]},               # the apps that may subscribe
)
```

| Part | Holds |
|---|---|
| `endpoints` | Up to 10 addresses, each by a name. HTTPS on a public name, at most 255 characters, no wildcard or fragment; not an IP address, a single-word host or a name inside a network (`.internal`, `.local`, …). `pace` names one of your balances ([below](#pace-an-endpoint)) |
| `accepts` | Up to 50 job names you take, each with the endpoint it arrives at, and `from_apps`, the other apps that may send it. An app always accepts its own jobs |
| `publishes` | Up to 50 events, each with the apps that may subscribe to it |

- Names of endpoints, jobs and events: a lowercase letter, then up to 39 lowercase letters, digits or hyphens.
- A list names at most 50 apps. An app named need not be registered yet.
- An update that removes an endpoint still named in `accepts` is refused. Removing a job, an event or an app from a
  list is allowed, and what was waiting because of it is cancelled within about 30 seconds.

## 2. Send a job

```python
job = await doorman.jobs.send("shop", "print-label", {"order": 7}, max_wait=3600, key="label:7")
status = await doorman.deliveries.get(job.id)
```

- `to` is one app, or a list of up to 100: one job for each, and `job.id` is then a list of IDs in the same order.
- `payload` is any JSON value, at most 64 KiB once encoded.
- `max_wait` is 1 to 604,800 seconds (7 days), and 7 days when left out. A job not delivered by then is `expired`.
- `key` (1 to 100 characters) makes a send safe to repeat: the same app and key within 24 hours gets the first send's
  answer, and nothing new is queued or charged. The SDK raises `DoormanError` when that first send went to other
  apps. Only a send or a publish that was accepted is remembered under its key: one that was refused leaves no key,
  and the same key sent again is tried anew.
- An app that does not exist, does not accept the job's name, or does not accept it from you: 404, the same for all
  three. The receiver's queue full (below): 429. A payload over 64 KiB: 413. A balance in `spend` short: 402
  ([below](#pay-for-a-send)).

**Send after your own database commits.** doorman cannot hold a send until your transaction commits. Commit first,
then send with a key made from what you committed; if the send fails or times out, send it again with the same key:

```python
order = save_order(...)        # your own database, committed
await doorman.jobs.send("shop", "print-label", {"order": order.id}, key=f"label:{order.id}")
```

## 3. Publish and subscribe

```python
published = await doorman.events.publish("order-shipped", {"order": 7}, key="shipped:7")
```

```python
# in crm
await doorman.events.subscribe("shop.order-shipped", endpoint="orders")
await doorman.events.unsubscribe("shop.order-shipped")
held = await doorman.events.subscriptions()    # [Subscription(event, endpoint)]
```

- A publish makes one copy for each app subscribed that the event's `publishes` list names. `published.copies` is
  the number of copies made, `published.skipped` the number of subscribers skipped. With no subscriber the publish is
  accepted and makes no copy. An event your definition does not list: 422.
- The publish answer gives numbers only. The publisher can still see which apps got a copy:
  `deliveries.list(publication=published.id)` gives each copy with the subscriber it went to (`to`) and its status,
  and the publisher's log has a line naming the subscriber for each copy that reached a final status.
- A subscriber is **skipped** when its queue holds 1,000 waiting from this publisher, or 10,000 in all. It gets no
  copy of this publish, and nothing is kept for it to receive later; the others get theirs. The skip is written to
  the publisher's and the subscriber's logs, in a line that names the subscriber. The publish does not wait for that
  line: it is written afterwards, within about 30 seconds.
- A subscription is to `<publisher>.<event>`, at one of your own endpoints. Subscribing again does nothing; with
  another endpoint it moves the subscription. A new subscriber gets only what is published afterwards. An event that
  does not exist and one you may not hear both answer 404; an endpoint you do not declare, 422. After `unsubscribe`,
  the copies still waiting for you are cancelled within about 30 seconds.
- An app holds at most 200 subscriptions (one more is 422). A subscription whose endpoint you have since removed, or
  whose publisher no longer lists you, makes no copy, but is still listed by `subscriptions()` and still counts toward
  the 200: remove it with `unsubscribe`.

## 4. Receive: the endpoint

doorman posts each delivery to the endpoint as JSON, with a callback token in `Authorization`. `verify` checks both
and gives the delivery:

```python
@app.post("/hooks/jobs")
async def hook(request: Request) -> Response:
    delivery = await doorman.deliveries.verify(request.headers, await request.body())
    work.put_nowait(delivery)    # an asyncio.Queue your own task reads: answer at once, work afterwards
    return Response(status_code=204)
```

| `Delivery` | |
|---|---|
| `id` | The delivery's ID |
| `kind` | `job` or `event` |
| `sender` | The app that sent the job or published the event |
| `name` | The job's name, or the event's |
| `payload` | The JSON value sent |
| `attempt` | Which attempt this is, from 1 |

- `verify` raises `Unauthenticated` (401) for anything that is not a delivery from doorman to your app: answer it with
  a 401.
- **Answer any 2xx quickly, then work.** An attempt that gets no 2xx within 10 seconds has failed. Work lost after
  your 2xx is your app's business.
- **At least once, in no promised order.** A delivery may arrive more than once, always with the same ID: if your app
  must not act twice, it compares delivery IDs itself.

## 5. What becomes of a delivery

| Status | Meaning |
|---|---|
| `pending` | Waiting: for its turn, a retry, the receiver to be enabled, or its pace |
| `delivering` | One attempt is in flight |
| `delivered` | The receiver answered 2xx. Final |
| `failed` | Every attempt failed. Final |
| `expired` | Waited longer than `max_wait`. Final |
| `cancelled` | Dropped while pending. Final |

- **An attempt fails** on anything but a 2xx within 10 seconds: a refused connection, a timeout, a redirect, any
  other status. Within the 10 seconds, the connection may take at most 3, and over HTTPS the TLS handshake at most 3
  more. The answer's body is not read, and `Retry-After` is ignored. The 10 seconds are for the call, after at most
  3 to look the endpoint's name up: an attempt takes at most 13 seconds.
- An endpoint that cannot be called (its name does not resolve, or resolves to an address that is not public) is a
  failed attempt, and counts as one of the six. Only the first address a name gives is tried.
- **Six attempts.** The retries wait 10 seconds, 1 minute, 5 minutes, 30 minutes and 2 hours: about 2 hours 36
  minutes in all, unless `max_wait` ends it sooner. `max_wait` counts from the send, waits between retries included.
- At most 4 attempts are in flight to one receiver at a time; the rest wait.
- Whether the receiver still accepts the job, the subscription, the endpoint's address, and whether the sender and
  the receiver are enabled are read again for every attempt: when it is taken from the queue, and once more just
  before the post. A delivery that is no longer allowed by then is not posted. It waits again, that attempt is not
  counted, and it is cancelled within about 30 seconds unless it is allowed again by then. A disabled sender's
  waiting deliveries are cancelled within about 30 seconds; a disabled receiver gets nothing, and its deliveries
  wait and may expire. A secret renewal cancels nothing.
- A delivery past its `max_wait` is never sent, but it still reads `pending`, and can still be cancelled, until the
  dispatcher's next sweep makes it `expired`: up to about 30 seconds.
- If the process delivering an attempt dies, the delivery is taken again within 60 seconds: the receiver may get it
  twice, with the same ID. An attempt that could not start within 45 seconds of being claimed is not made, and is
  taken again a minute after it was claimed; it counts as one of the six.
- `delivering` is never cancelled or expired: a cancel that finds it in flight does not cancel it.

## 6. Read and cancel what you sent

```python
status = await doorman.deliveries.get(job.id)            # .status, .attempts, .http_status
failed = [d async for d in doorman.deliveries.list(status="failed")]
copies = [d async for d in doorman.deliveries.list(publication=published.id)]
cancelled = await doorman.deliveries.cancel(job.id)      # the IDs that were cancelled
```

An app reads and cancels only what it sent. `get` and `cancel` take one ID or a list of up to 100; `list` walks every
page. Only a `pending` delivery can be cancelled. A cancel answers as soon as it is written; its line in the logs
(below) is written afterwards. These calls, and `subscriptions()`, are checked when the request arrives only: one
that arrived just before the app was disabled, or its secret renewed, may still be done just after. doorman removes a payload as soon as its delivery is final
(`delivered`, `failed`, `expired` or `cancelled`), and the delivery itself 30 days later; an event's copy only once
every copy of its publish has been final for 30 days.

## Pay for a send

`spend` takes credits from the sender's own [balances](credits.md): a name (1 credit), a name and an amount, a
mapping, or a list of names and pairs.

```python
job = await doorman.jobs.send("shop", "print-label", payload, spend="labels:acme")
pub = await doorman.events.publish("order-shipped", payload, spend=("events:acme", 5))
```

| When | Then |
|---|---|
| A send | Taken once for each job: a send to three apps takes three times. `.charged` says what was taken |
| A publish | Taken once, not for each copy; nothing when no copy is made |
| A balance is short | 402, with `retry_after` when it will refill; nothing is queued or taken |
| Several balances | All or none, as `take` |
| A balance does not exist | Ignored; it is not in `.charged` |
| A job fails, expires or is cancelled | Its credits go back, once, never above the capacity, in the same step as the status change |
| Every copy of a publish is final and none was delivered | Its credits go back, once, up to about 30 seconds later |
| The balance was deleted meanwhile | The credits go to a balance of that name if there is one again; otherwise they are dropped |

## Pace an endpoint

`Endpoint(url, pace="hooks")` makes each attempt to that endpoint take 1 credit from your own balance `hooks`, so the
balance's refill sets how fast doorman calls you:

```python
await doorman.credits.create("hooks", capacity=10, refill=Steady(10, per=MINUTE))
```

When the balance is short, the delivery waits, which is not an attempt, until the balance would hold a credit (60
seconds when it never refills by itself); it may expire meanwhile. With no balance of that name, nothing is paced.
While a balance is short, every delivery it paces waits together, whoever sent it; your deliveries to other endpoints
go ahead. A credit taken for an attempt is not given back when the attempt fails, nor when the delivery turned out
to be no longer allowed just before the post and was not sent.

## Security

**Check every callback.** Each `POST` carries `Authorization: Bearer <token>`, a token Keycloak issued to doorman's
`doorman-callbacks` client for your app alone. `deliveries.verify` checks it. An app that does not use the SDK must
refuse the request (401) unless the token passes all six checks:

1. Its signature is RS256, by one of the realm's keys (`<realm>/protocol/openid-connect/certs`).
2. `iss` is the realm's issuer.
3. `exp` has not passed.
4. `aud` is exactly your app's client ID: that text, or a list holding only it. Containing it is not enough.
5. `azp` is `doorman-callbacks`.
6. `typ` is `Bearer`.

No app can obtain such a token, and one is useless against doorman, Keycloak or any other app.

- **The body is not signed.** The token proves that doorman called your app, not what the body holds, and it can be
  replayed to your app until it expires, 5 minutes after it was issued. Serve your endpoints over HTTPS, and use the
  delivery ID to ignore a repeat.
- **Where doorman calls.** Only an endpoint your definition declares, over HTTPS, following no redirect. The name is
  looked up at every attempt; if any address it gives is not a public internet address (loopback, private,
  link-local, and the like), nothing is sent and the attempt fails. The connection goes to the address that was
  checked. A receiver reachable only through NAT64 (its name gives only `64:ff9b::/96` addresses) cannot be called.
- No payload or callback token is ever written to a log. Each final status is one line in the sender's and in the
  receiver's log stream, with the delivery's ID, kind, name, both apps, status, attempts and HTTP status. The
  dispatcher writes every such line; the line of a delivery you cancelled, and a skipped subscriber's, within about
  30 seconds of the call. A line is lost if Loki does not take it, and one of a cancel or a skip also if 10,000 newer
  ones wait to be written; the delivery is not affected.

## On your machine

The local stack runs with `ALLOW_LOCAL_CALLBACKS=true`: an endpoint may then be plain HTTP on any host, such as
`http://notes:9100/hooks/jobs` for a container on doorman's Docker network, and the address checks above are skipped.
A server never sets it ([For operators](../operators.md#jobs-and-the-dispatcher)).

## Limits

Sends: 600 a minute per app and 1,200 per client address, counted apart from other calls; each app a job is sent to
counts, and a publish counts once. Subscribing, unsubscribing, and reading or cancelling a list of deliveries count
once for each distinct event or ID, against the app's 600 calls a minute. Every limit is in
[HTTP API](../reference/http-api.md#limits).
