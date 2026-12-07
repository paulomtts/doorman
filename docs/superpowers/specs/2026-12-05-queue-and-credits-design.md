# A queue that delivers, and credits

Status: **approved by the owner 2026-12-05**, proposals and calls included. It is built. The new rule wording was
approved on 2026-12-06 and 2026-12-07 and is in `docs/rules/invariants.md` (see "Rules"). Three kinds of statement are kept apart: the owner's requirements and
decisions (restated here in plain words and marked as the owner's), proposals the owner was shown but did not confirm
**(proposal)**, and decisions made while writing this **(call)**. Proposals and calls are the owner's to overrule. The
owner answered four questions on 2026-12-05; their answers, five changes they approved the same day, and one decision
made when they confirmed the build plan (a publish and the waiting caps) are in the text, marked "owner, 2026-12-05".
On 2026-12-06, with the features built, the owner decided three more: when a payload is removed, what a publisher may
see, and where a late refund lands. The same day the owner answered the twelve questions that the rules page
(`docs/rules/proposed.md`) asked about the built code: ten kept the code as it was and are written into the text
where the design had been silent or different, and two changed it (consent is read again just before each post; a
cancel and a publish's skip no longer wait on the log server). All are in the text, marked "owner, 2026-12-06", and
listed at the end. No question is left open.

## Intent

Two things every app ends up building, built once.

- **A queue that delivers** (the owner's requirement). An app hands doorman a job, which waits in a queue of its
  own; doorman dispatches it by calling the target back by webhook, and the target is usually the app that sent it.
  doorman runs no job: it only notifies, and a payload may travel with the notification. Its whole concern is that the
  job reaches the target; whether the target then finishes the work is not doorman's business.
- **Credits** (the owner's requirement). doorman keeps a count of what is available and refills it over time. It
  stores quantities only: an app asks whether it has enough for an action before it takes that action. The owner
  called them tokens; they are called credits here, because "token" already means a sign-in token **(proposal)**.

**Goals.** An app sends a job to itself or to another app; publishes an event that subscribed apps receive (the owner
asked for both the addressed send and publish/subscribe); subscribes and unsubscribes while it runs; keeps as many
balances as it wants, with more than one way of refilling (both the owner's requirements); may pay for a send from a
balance. Every route has an SDK method; the
SDK imports no web framework; a call that takes one value also takes a list.

**Non-goals** (not now): running jobs, knowing whether the work finished, order of delivery, exactly-once, delayed or
repeating sends, priorities, redelivering a failed job (the sender sends again), delivering to an address that is not a
registered app, a screen for queues, money.

**Anti-goals** (never): doorman runs app code; doorman calls an address given at runtime; an app receives what it did
not declare it accepts; a payload in a log; deliveries slowing sign-in or permission checks; one app reading or
spending another's balance.

## Constraints

- Postgres is the only store doorman has; there is no Redis or broker in `compose.yaml`, and none is added.
- doorman's code is synchronous (SQLModel on psycopg, `httpx.Client`), tested on SQLite with fakes.
- One schema: `m0001_initial.py` creates the tables at start, and `alembic check` compares the database with them.
- Changes to an app wait on its advisory lock: at most 10 in line per process, 30 seconds. Too slow for credits.
- A request body is at most 256 KiB (P-15). The per-app limit is 600 requests a minute, 1,200 per address.
- The architecture profile and the rules in `docs/rules/invariants.md` change only with the owner's approval.

## Approaches

| Queue | Trade-off | |
|---|---|---|
| **Our own table and loop in Postgres** | No new package or schema; we write claiming and crash recovery, below | **Chosen by the owner, 2026-12-05**, replacing their earlier choice of PgQueuer |
| PgQueuer (MIT, on Postgres, v2.3.1) | See the note under these tables | Not used |
| Procrastinate | Same family as PgQueuer | Not chosen |
| Hatchet | A separate server to run and secure | Not chosen |
| pushq | | Rejected by the owner as too young |

| Proving a callback is doorman's | Trade-off | |
|---|---|---|
| **A Keycloak token for each receiver** | Apps check it with the keys and code they already have; does not seal the body; replayable to the same receiver for 5 minutes | **Chosen by the owner**, if the investigation passed. It passed |
| doorman signs each callback | Seals the body; a new key for doorman to keep and for every app to fetch and trust | Fallback, not needed |
| A shared secret per app | Simple; a second secret per app to store, renew and leak | Rejected |

| Credits | Trade-off | |
|---|---|---|
| **Our own table** | About one table and one pure rule; refill is arithmetic on a stored amount and time | **Chosen by the owner**: build our own |
| OpenMeter | A metering product with its own services to run | Not chosen |
| A Redis-based limiter | Needs Redis, which the stack does not have | Not chosen |

Procrastinate, Hatchet and OpenMeter are described from general knowledge; only PgQueuer was read (2026-12-05).

**Why PgQueuer was not used.** It gives claiming, retries and crash recovery. It does not give a maximum wait. Its
limits belong to "entrypoints" named in code at start, not to apps that register while it runs. With doorman's driver
(psycopg) it cannot enqueue inside our transaction. We needed our own `deliveries` table anyway, for statuses, expiry,
caps and refunds, so it would have meant two records kept in step, plus seven packages, a second schema with its own
upgrade tool, and async workers in synchronous code.

## What an app declares

Three optional parts of the definition; registered, updated, read back and compared like the rest.

```python
Definition(
    name="shop", ...,
    endpoints={"jobs": "https://shop.example/hooks/jobs",
               "billing": Endpoint("https://shop.example/hooks/billing", pace="hooks")},
    accepts={"print-label": "jobs",                                  # from itself only
             "refund": Accept("jobs", from_apps=["billing"])},       # from itself and billing
    publishes={"order-shipped": ["crm", "billing"]},                 # who may listen
)
```

- **Addresses have names (call).** The two sketches differed: one put the URL inside `accepts`, one named endpoints.
  This design keeps named endpoints only. A job name and a subscription both point at an endpoint by name, so an
  address is written once and never sent at runtime. `Accept(url=...)` is dropped.
- **Consent is given by whoever is exposed (proposal).** `accepts` is the receiver saying which jobs it takes and from
  whom. `publishes` is the publisher saying who may listen. An app always accepts its own jobs **(call)**.
- `pace` names one of the receiver's own balances; see "How the features meet".
- Names of jobs, events and endpoints: a lowercase letter, then up to 39 lowercase letters, digits or hyphens **(call)**.
- At most 10 endpoints, 50 job names, 50 events, 50 apps in any one list **(call)**.
- An address follows the rule redirect addresses already follow: HTTPS, at most 255 characters, no wildcard or
  fragment. It may not be an IP address, a single-word host or a name inside doorman's network **(call)**.
- A name in `from_apps` or `publishes` need not be a registered app; listing it tells nothing **(call)**.
- An update that removes an endpoint still named by `accepts` is refused. Removing a job name, an event or an app from
  a list is allowed, and what was waiting because of it is cancelled **(proposal)**.

## Calls

```python
job = await doorman.jobs.send("shop", "print-label", payload, max_wait=3600, spend="labels:acme")
pub = await doorman.events.publish("order-shipped", payload, spend=("events:acme", 5))
await doorman.events.subscribe("billing.invoice-paid", endpoint="billing")
await doorman.events.unsubscribe("billing.invoice-paid")
delivery = await doorman.deliveries.verify(headers, body)   # in the app's webhook route
```

| SDK | Route (shape is the builder's call) | One or a list of | Answer |
|---|---|---|---|
| `jobs.send(to, name, payload, max_wait=, spend=, key=)` | `POST /jobs` | target apps | `.id` (or a list), `.charged` |
| `events.publish(event, payload, max_wait=, spend=, key=)` | `POST /events/{event}` | | `.id`, `.copies`, `.skipped`, `.charged` |
| `events.subscribe(event, endpoint=)` | `PUT /subscriptions` | events | |
| `events.unsubscribe(event)` | `POST /subscriptions/remove` | events | |
| `events.subscriptions()` | `GET /subscriptions` | | the app's own |
| `deliveries.get(id)` | `GET /deliveries/{id}` | IDs | `.status`, `.attempts`, `.http_status` |
| `deliveries.list(status=, publication=)` | `GET /deliveries` | | what the app sent, each with its receiver, 100 a page |
| `deliveries.cancel(id)` | `POST /deliveries/cancel` | IDs | which were cancelled |
| `deliveries.verify(headers, body)` | none: checked in the app | | `.id .kind .sender .name .payload .attempt` |

- The sender is the app the token names, never a field of the body **(proposal)**.
- `payload` is any JSON value, at most 64 KiB once encoded **(proposal)**. It fits the 256 KiB body limit; no route
  needs a limit of its own. A send to several apps carries one payload and makes one job each.
- `max_wait`: whole seconds, 1 to 604,800 (7 days). Left out, the job may wait 7 days and no longer **(call)**.
- `key`: any text up to 100 characters the sender chooses. The same sender and key again within 24 hours gets the first
  answer and nothing new is queued or charged **(call)**. It is how a network retry is made safe.
- **A limit:** doorman cannot send "only after your database commit". The guide will show the pattern: send after the
  commit, and retry with the same `key`. Nothing is built for it.
- `send` to an app that does not exist, does not accept that name, or does not accept it from this sender: one and the
  same answer, 404 **(proposal)**. `subscribe` to an event the app may not hear, or that does not exist: the same 404.
- `publish` of an event the definition does not list: 422. With no subscriber it is accepted, makes no copy and charges
  nothing **(call)**. The publish answer tells the publisher how many copies were made, not for whom **(call)**.
- **What a publisher may see (owner, 2026-12-06).** A publisher may see which apps got a copy. The publish answer
  still gives only numbers (`.copies`, `.skipped`). The delivery list names receivers: `deliveries.list(publication=)`
  gives each copy with the app it went to and its status. So do the publisher's log lines: one for each copy that
  reached a final status, and one for each skipped subscriber, each naming the subscriber. This relaxes the earlier
  call that a publisher is never told for whom.
- **A publish and a full queue (owner, 2026-12-05).** A subscriber whose queue is over a waiting cap (1,000 from this
  publisher, or 10,000 in all) is skipped: it gets no copy of this publish, the other subscribers get theirs, and the
  publish is not refused. A skip never fails silently: it is written to the logs (see "How the features meet").
  Nothing is kept for the skipped subscriber to receive later; dead-lettering is for later, not now. The publisher is
  also told how many subscribers were skipped, `.skipped`, a number and not for whom **(call)**; `.copies` stays the
  number of copies made. The skip's line in the publisher's log does name the skipped subscriber (owner, 2026-12-06).
- One subscription per app and event. Subscribing again does nothing; with another endpoint it moves the subscription
  **(call)**. A new subscriber gets only what is published afterwards **(proposal)**. At most 200 per app **(call)**.
- A sender reads and cancels only what it sent. A receiver sees a delivery only when it arrives.

**What the receiver gets.** One `POST` to the endpoint's address:

```
Authorization: Bearer <a Keycloak token whose audience is the receiver>
{"id": "…", "kind": "job", "sender": "billing", "name": "refund", "payload": {…}, "attempt": 1}
```

Everything but the token is in the body **(call)**, so `verify(headers, body)` needs nothing else. For an event,
`kind` is `event`, `sender` is the publisher and `name` is the event. The receiver answers any 2xx quickly and works
afterwards; work lost after that is the app's business **(proposal)**. `verify` raises `Unauthenticated` unless the
token passes all six checks under "Security". The SDK does not detect repeats: an app that must not act twice compares
delivery IDs itself (owner, 2026-12-05).

## Delivery

A job waits in the receiver's queue: what waits to be delivered to one app (owner, 2026-12-05). Delivery is at-least-once and in no
promised order; the ID is how a receiver ignores a repeat **(proposal)**.

| Status | Meaning |
|---|---|
| `pending` | Waiting: for its turn, for a retry, for the receiver to be enabled, or for the receiver's pace |
| `delivering` | One attempt is in flight |
| `delivered` | The receiver answered 2xx. Final |
| `failed` | Every attempt failed. Final |
| `expired` | Waited longer than `max_wait`, or 7 days. Final |
| `cancelled` | Dropped while pending. Final |

These replace the owner's first list (pending, running, complete, timeout), as proposed after the owner said that
whether a job is done is not doorman's concern **(proposal)**.

| From | To | When |
|---|---|---|
| `pending` | `delivering` | The dispatcher takes it: receiver enabled, a place free, pace paid |
| `delivering` | `delivered` | 2xx within 10 seconds |
| `delivering` | `pending` | The attempt failed, or its lease ran out (the dispatcher died), and attempts are left |
| `delivering` | `pending` | Read just before the post, the delivery was no longer allowed: nothing is posted, and the attempt is not counted (owner, 2026-12-06) |
| `delivering` | `failed` | The sixth attempt failed, or its lease ran out |
| `pending` | `expired` | `max_wait` or 7 days have passed since it was accepted |
| `pending` | `cancelled` | The sender cancels; the sender is disabled; consent or the subscription is withdrawn |

- No other transition exists. `delivering` is never expired or cancelled: the owner required that a job, once
  started, cannot be dropped. A cancel that finds it `delivering` answers "not cancelled".
- Each transition is one conditional statement, so a cancel and a claim cannot both win.
- **A final status removes the payload (owner, 2026-12-06).** The statement that makes a delivery `delivered`,
  `failed`, `expired` or `cancelled` also removes its payload, so both happen or neither. Nothing reads a payload
  after that: an answer repeated for a `key` holds IDs and charges only, and a delivery put back to `pending` after a
  failed attempt or a lost lease is not final and keeps its payload for the next attempt. The record stays 30 days.
- **`max_wait` also counts between retries (call).** A job that failed once and is waiting is `pending` again, and
  expires like any other. The other reading (only before the first attempt) would let a retried job outlive its limit.
- **An attempt fails** on anything but a 2xx within 10 seconds: a refusal to connect, a timeout, a redirect, any
  other status **(call)**. Within the 10 seconds, the connection may take at most 3, and over HTTPS the TLS handshake
  at most 3 more. The answer's body is not read. `Retry-After` is ignored **(call)**. The 10
  seconds are for the call, after at most 3 to look the name up (owner, 2026-12-06): an attempt takes at most about
  13 seconds from start to result. An endpoint that cannot be called (its name does not resolve, or resolves to an
  inner address) is a failed attempt and counts; only the first address of a name is tried.
- **Six attempts (call):** the retries wait 10 seconds, 1 minute, 5 minutes, 30 minutes, 2 hours. About 2 hours 36
  minutes in all, unless `max_wait` ends it sooner.
- Consent, the subscription, and whether the sender is enabled are read again at every attempt.
- **Read again just before each post (owner, 2026-12-06).** Reading them once in the claim round, a few seconds
  before the post, is not enough. The dispatcher reads them a second time on the attempt's own thread, just before
  it posts: the sender, the receiver, for an event's copy the subscription, and the endpoint's address. The post is
  made only if the sender and the receiver are enabled, the consent is still there, and the endpoint still has the
  address the delivery was claimed for. Otherwise nothing is posted. The delivery goes back to `pending`, due at
  once, and the attempt is not counted: the next attempt carries the same number. The next claim or sweep then
  cancels it and gives back what a job spent, or takes it again if it is allowed by then; a delivery to a disabled
  receiver waits, as any does. A pace credit already taken for the attempt stays spent. If the second read fails,
  nothing is posted and nothing is written: the lease runs out and the attempt counts. This is still not the same
  instant as the post: a name lookup (at most 3 seconds) and the connection lie between them **(call)**.
- **Withdrawn consent is not acted on at once (owner, 2026-12-06).** An update that removes consent cancels nothing
  itself. The waiting deliveries are cancelled by the next claim or sweep, about 30 seconds later, and stay if the
  consent is given back in between.

| Limit **(call)** | Value | Over it |
|---|---|---|
| Payload | 64 KiB | 413 |
| Waiting from one sender for one receiver | 1,000 | A send: 429. A publish: that subscriber is skipped (owner, 2026-12-05) |
| Waiting for one receiver in all | 10,000 | A send: 429. A publish: that subscriber is skipped (owner, 2026-12-05) |
| Attempts in flight to one receiver | 4 | The rest wait |
| Attempts in flight per dispatcher process | 20 | The rest wait |
| Sends and publishes, per app a minute (a list counts each target) | 600, counted apart from other calls | 429 |
| Payload kept after a final status | Not kept: removed with the change to a final status (owner, 2026-12-06; the call was 3 days) | |
| The delivery's record without payload | 30 days after the final status, then deleted | |

**The dispatcher** is a second process from the same image, `python -m app.bootstrap.dispatcher`, a new `compose.yaml`
service with no published port **(proposal: apart from the API, so a flood cannot slow sign-in or checks)**. Several
may run. It holds the `doorman-callbacks` secret; the API does not. It is synchronous, like the rest: one loop and 20
worker threads **(call)**.

**The claim loop (call).** The `deliveries` row is the only record. Every second, and again at once after a round
that found work, each dispatcher does this:

1. Lists the receivers that have a delivery due (`pending`, its retry time passed), oldest first, skipping disabled
   receivers. It stops when its 20 threads are busy.
2. For each receiver, gets the callback token (kept until 60 seconds before it ends). No token: skip the receiver.
3. In one transaction, takes `pg_try_advisory_xact_lock` on `claim:<receiver>`. Not free: another dispatcher is
   claiming for that receiver; skip. The key is not the app's own lock, so it never waits behind an app's changes.
4. Under that lock: puts back every `delivering` row of the receiver whose lease has run out (`pending`, or `failed`
   if it was the sixth attempt); counts the receiver's `delivering` rows; selects up to `4 - count` due rows, oldest
   first, `FOR UPDATE SKIP LOCKED`; drops those whose sender is disabled or whose consent is gone
   (`cancelled`); takes the pace, if any; marks the rest `delivering`, adds one to `attempts`, and sets the lease to
   now + 60 seconds. Commits.
5. Each claimed row goes to a thread. The thread first reads again whether the delivery is still allowed (above;
   owner, 2026-12-06). If it is: one `POST`, at most 10 seconds, with no transaction open, then one statement
   writes the result, only `WHERE status = 'delivering' AND attempts = <the number it claimed with>`. A dispatcher that
   lost its lease therefore changes nothing. If it is not: no `POST`, and one statement with the same `WHERE` puts
   the row back to `pending` with one attempt fewer. That statement is tried once and never repeated, so a row taken
   again under the same number is never put back by its earlier holder **(call)**.

- **The pace in step 4 (owner, 2026-12-06, as built).** Deliveries are still taken oldest first. Before anything is
  locked, the claim reads the receiver's pace balances once and shares out the credits they hold among the oldest
  paced deliveries. When a pace balance has no credit left for a delivery, every due delivery that balance paces
  waits together, whoever sent it, until the balance would hold a credit again, or 60 seconds when it never would by
  itself; no attempt is counted. The claim then reads on to the next due deliveries, so those to an endpoint
  without a pace, or with a pace that has credit, are not held back. Only then are the credits taken, under the
  balance's lock; a delivery found short only at that point waits alone. Each attempt takes 1, a retry too, and a
  credit taken is not given back if the attempt fails or is not made.
- **A round is bounded (owner, 2026-12-06, as built).** It lists at most 100 receivers, those with the fewest
  attempts in flight first, visits no new one once 5 seconds have passed, and hands out its attempts when it ends.
  It reads each app once; the read before the post is the second. No post begins later than 45 seconds after its
  claim.
- **No token (owner, 2026-12-06, as built).** When Keycloak refuses a token for a receiver, that receiver's due
  deliveries wait 60 seconds and the round goes on. While Keycloak does not answer, the round ends at that receiver:
  those listed after it wait for the next round, also those whose token the dispatcher still holds.

- **Once.** A row is claimed by one statement that locks it, so two dispatchers never both take it.
- **The cap of 4 holds with several dispatchers**, because counting and claiming for one receiver happen under that
  receiver's lock: nobody else can count at the same time.
- **After a crash.** The dead dispatcher's rows stay `delivering` until their lease ends, at most 60 seconds, and the
  next claim for that receiver puts them back. The lost attempt counts as one of the six. The receiver may get the
  delivery twice, with the same ID. A delivery put back is due at once, without the wait a failed attempt gets
  (owner, 2026-12-06): its lease has already been waited out.
- **Fair between receivers.** Each receiver gets at most its 4 places a round, so a full queue for one app does not
  hold back another's.
- **The sweep**, every 30 seconds, by whichever dispatcher gets `pg_try_advisory_lock('sweep')`: writes the log lines
  the API kept for it (owner, 2026-12-06; see "How the features meet"), expires, cancels what
  lost its sender or consent, returns credits, removes old records and keys. Expiry is the sweep's: a delivery past
  its `max_wait` is never taken for an attempt, but reads `pending` until the next sweep. A payload does not wait for the sweep
  (owner, 2026-12-06); the sweep only removes one that a final delivery still has, which a version that kept payloads
  may have left. Every step is a conditional statement, safe to run twice.
- An index on status and retry time keeps the idle loop to one small query a second.

## Credits

```python
await doorman.credits.create("ai:user-42", capacity=100, refill=Steady(100, per=HOUR))
answer = await doorman.credits.take("ai:user-42", 3)    # answer.ok  answer.left  answer.retry_after
await doorman.credits.give("ai:user-42", 3)             # put some back
await doorman.credits.charge("ai:user-42", 40)          # a cost known only afterwards
```

A balance belongs to one app and has a name the app invents (1 to 200 characters, no control characters), a capacity
(1 to 1,000,000,000,000) and a refill mode **(call)**. doorman gives the name no meaning.

| Call | Does | One or a list of |
|---|---|---|
| `create(name, capacity=, refill=Never(), start=None)` | Makes it, full unless `start` says less. If it exists: sets the settings and keeps the amount (owner, 2026-12-05); see below | names |
| `take(name, amount=1, key=)` | Checks and takes in one step **(proposal)** | names, or `{name: amount}` |
| `give(name, amount, key=)` | Adds, never above capacity | names, or `{name: amount}` |
| `charge(name, amount, key=)` | Subtracts whatever the balance holds; may go below zero **(proposal)** | names, or `{name: amount}` |
| `read(name)` | `.amount .capacity .refill` as of now | names |
| `list(prefix=, after=)` | The app's balances, 100 a page | |
| `delete(name)` | Removes it. Missing: nothing | names |

- Amounts are whole numbers, 1 or more. A balance is never above its capacity, and never below zero except through
  `charge` **(proposal)**.
- **`take` is all or nothing (proposal).** Enough: the amount goes, `ok` is true, `left` is what remains. Short:
  nothing changes, `ok` is false, `left` is what is there, `retry_after` is the seconds until it would be enough
  (`None` if it never will by itself). Over a list, every balance has enough or none is touched; `left` is then per name.
- A balance below zero refuses every take until refills or `give` bring it back.
- `take` on a balance that does not exist is an error (404), not a "no": a misspelled name must not pass for an empty
  balance **(call)**. More than the capacity is a 422.
- `key`: the same app and key again within 24 hours returns the first answer and changes nothing **(proposal)**.
- Rate limit: 6,000 a minute per app and 12,000 per address, counted apart from every other call **(call)**; a list
  counts once per balance. Today's 600 would make a per-request limiter useless.
- **The light calls (owner, 2026-12-06, as built).** Credit calls, and reading, listing and cancelling deliveries
  and listing subscriptions, are checked at the door only: one admitted just before a disable or a cut-off may still
  be done just after. The delivery and subscription calls, subscribing and unsubscribing included, count with an
  app's ordinary calls (600 a minute per app, 1,200 per address); credit calls keep their own 6,000.
- Credit calls take the row's own lock, not the app's advisory lock **(call)**: that line holds 10.
- At most 1,000,000 balances per app (owner, 2026-12-05); one more is refused with a clear error.

**`create` on a balance that exists** never refills it, so an app can call it at every start (two of the owner's apps
set up their limits that way). The details are calls **(call)**:

| Case | What happens |
|---|---|
| Same capacity and refill | Nothing at all: the amount and the refill clock are untouched |
| Any setting differs | First the refill earned so far is added under the old settings. Then the new ones take over, and the refill clock starts now |
| The new capacity is below the amount | The amount is cut to the new capacity |
| The new capacity is above the amount | The amount stays; only refill or `give` raise it |
| `start=` | Ignored: it only says what a new balance begins with. `give` and `charge` move an existing amount |
| A debt from `charge` | Kept as it is; the new mode treats it as the table below says |

There is no separate `change` call **(call)**: it would only repeat `create`. To change one setting, send both.
The ceiling counts only balances that are new.

**Refill** is worked out from the stored amount and a stored time whenever the balance is touched; no timer runs
**(proposal)**. Times are doorman's clock, in UTC.

| Mode | Exactly |
|---|---|
| `Never()` | Only `give` adds |
| `Steady(n, per=s)` | `n` credits every `s` seconds, one at a time: `Steady(100, per=HOUR)` adds 1 every 36 seconds. Time that has not yet earned a whole credit is kept. A full balance earns nothing and banks no time |
| `Reset(DAILY)`, `WEEKLY`, `MONTHLY` | Back to capacity at 00:00 UTC each day, each Monday, or the 1st of each month. A debt is wiped **(call)** |

`per` is 1 second to a year; `MINUTE`, `HOUR`, `DAY` and `WEEK` are constants. Under `Steady` a debt is paid off by
the refill; under `Never` only `give` pays it.

## How the features meet

The owner asked for a map of how the features act on each other.

| | Rule | |
|---|---|---|
| `spend` on `send` or `publish` | Taken from the **sender's** own balance, once per job and once per publish, not per copy | proposal |
| The balance does not exist | Ignored; `.charged` is empty | owner |
| The balance exists but is short | Refused at once (the owner's decision): 402, nothing queued, `retry_after` given | owner |
| The `spend` is more than the balance can ever hold | The same 402, with no `retry_after`; not a 422 | owner, 2026-12-06 |
| Several balances in `spend` | All or nothing, like `take` | call |
| A job fails, expires or is cancelled | The credits go back, once, never above capacity | proposal |
| A publish | Credits go back only when every copy is final and none was delivered. The sweep gives them back, about 30 seconds after the last copy ended, not the step that ends that copy; never, if no refund could be made for 30 days and the copies were deleted | proposal; by the sweep: owner, 2026-12-06 |
| A publish with a skipped subscriber | Charged once if at least one copy was made. If every subscriber was skipped no copy was made, so nothing is charged, as with no subscriber at all; `.charged` is empty | call |
| The skip's log line | One line in the publisher's and in the skipped subscriber's log stream: publication ID, event, both apps, and that the subscriber's queue was full. The publisher's line so names the skipped subscriber. Never the payload. Not counted against the app's log allowance. Lost if Loki is down. The publish does not wait for it (see "Lines the API does not write") | owner (that it is logged, 2026-12-05; that the publisher may see the name, that such a line is notice enough, and that the publish does not wait for it, 2026-12-06); the rest is a call |
| The balance was deleted meanwhile | Nothing to return to; dropped | call |
| The balance was deleted and made again under the same name meanwhile | The late refund lands in the new balance, never above its capacity. A refund goes to the app's balance of that name; doorman does not tell the two apart | owner, 2026-12-06 |
| A receiver's `pace` | Each attempt takes 1 from the receiver's balance. Short: the delivery waits (not an attempt) and may expire. No such balance: no pacing | proposal; "each attempt" is a call |
| A disabled sender | Cannot send or publish. Its pending deliveries are cancelled and refunded | proposal |
| A secret renewal | Cancels nothing: what was already accepted is still delivered (owner, 2026-12-05). A send on a token from before the cut-off is refused, as any call is | owner |
| A disabled receiver | Nothing is sent to it. Its deliveries wait and may expire | proposal |
| A disabled app's balances and subscriptions | Kept. Its calls are refused at the door as today | call |
| Users and permissions | The queue checks none. A payload may carry a user ID, which names the same person in every app | proposal |
| Removing a member | Touches no balance, even one named after them | proposal |
| Logs | Each final status is one line in the sender's and in the receiver's log stream: ID, kind, name, both apps, status, attempts, HTTP status. For an event's copy the publisher's line so names the subscriber. Never the payload. Not counted against the app's log allowance. Lost if Loki is down. So one app's deliveries add lines to another app's logs | proposal; the last two are calls; that a publisher may see the subscriber's name, and that doorman writes its own lines into both apps' streams: owner, 2026-12-06 |
| Lines the API does not write | A cancel, and a publish that skips a subscriber, answer without waiting on the log server. In the transaction that makes the change, the API stores which delivery or publication a line is due for, in a table of its own (`outcome_lines`: an ID only, never a payload). The dispatcher's sweep takes those rows, removes them, and then writes the lines: within about 30 seconds. A row is taken by one dispatcher, so a line is not normally written twice; a line the log server does not take is lost, as any is. At most about 10,000 rows are kept: a request that stores one more drops the oldest unwritten, so the table stays small when no dispatcher runs | owner, 2026-12-06 (that the request does not wait, the new table, and that a line may still be lost); the rest is a call |
| Calls with lists | A list is checked whole first, counts once per entry against the limits, and stops at 100 entries, as P-01, P-03 and P-08 say | call |
| A definition update | Still made under the app's lock. Sends and credits do not wait for it | call |
| Sign-in, sessions, branding, members only | Untouched | |

**Spending and queueing cannot disagree.** The take, the delivery rows and (for a refund) the status change are one
Postgres transaction: both happen or neither **(call)**. Rows are locked in name order, so two calls cannot block each
other for ever. The delivery row is the job, so there is nothing else to keep in step: never charged without a job,
never a job without the charge.

## Security

- **Callback tokens**, as proven live on Keycloak 26.8.2 with no preview feature and no new admin right. One
  confidential client, `doorman-callbacks`: service account only, full scope off, only the `basic` default scope,
  300-second tokens. One optional client scope per app, `callback-<app>`, with an audience mapper for that app. doorman
  makes it at registration with the `manage-clients` right it already has, and removes it if registration fails
  (INV-06). The dispatcher asks for `client_credentials` with exactly one `scope=callback-<app>` and reuses the token
  until 60 seconds before it ends **(call)**. 200 apps were tested.
- **The receiver checks six things:** RS256 signature against the realm's keys; issuer; expiry; `aud` exactly equal to
  itself, not merely containing it; `azp` equal to `doorman-callbacks`; `typ` equal to `Bearer`. An app cannot obtain
  such a token, and one is useless against doorman, Keycloak's admin or any other app.
- **Known costs.** The token does not seal the body, and can be replayed to the same receiver for 5 minutes. HTTPS and
  the delivery ID are the answer to both.
- **Where doorman will call (proposal).** Only a declared endpoint. HTTPS only. No redirect is followed. The name is
  resolved at each attempt and refused if it is a loopback, private, link-local or otherwise internal address; the
  connection goes to the address that was checked **(call)**. `ALLOW_LOCAL_CALLBACKS=true` lifts this on a developer's
  machine only, like `ALLOW_LOCAL_REDIRECTS` **(call)**.
- No payload, callback token or the `doorman-callbacks` secret appears in a log, an error or a `repr`.
- A sender cannot tell "no such app" from "not allowed". Nobody reads another app's balances, deliveries or
  subscriptions. A publisher does see which of the apps it lets listen got a copy of what it published, or were
  skipped (owner, 2026-12-06); it sees nothing else of their subscriptions.

## If something fails

| What | Then |
|---|---|
| Postgres is down | Sends and credit calls answer 503; nothing is charged or queued |
| The dispatcher is down | Sends are accepted and wait; they are expired, cancelled and refunded only once one runs again. The lines of cancels and of skipped subscribers wait, at most about 10,000, the oldest dropped. Sign-in and checks are unaffected |
| Keycloak is down | No token, so nothing is claimed and no attempt is counted; tried again every round |
| The receiver is down, slow or answers an error | The attempt failed; retries; `failed` after the sixth |
| The dispatcher dies during an attempt | The delivery is taken again when its lease ends, within 60 seconds: the receiver may get it twice, with the same ID |
| The receiver's 2xx is lost | Sent again; the same ID |
| Loki is down | The result line is lost; the delivery is not affected |

## Rules, profile and deployment

**Rules.** The owner approved on 2026-12-05 that the rules below and the architecture profile may change, so that one
app reaches another only with that app's declared consent. The new wording was approved on 2026-12-06 and 2026-12-07, before
the proofs, and is in `docs/rules/invariants.md`.

| Rule | Why it is touched |
|---|---|
| INV-07 "Nothing in a request can name another app" | A send names a target and a subscription names a publisher. The sender still comes only from the token |
| INV-08 "No app reads or changes another app's…" | Apps now reach each other, but only where the exposed app consented. Balances join the list of what is each app's own |
| INV-10, INV-11 | Sends are re-read against the disabled flag and cut-off as they are written, without the lock, like a log push (X9). Credit calls are checked at the door only: one admitted just before a disable may land just after **(call)**. INV-10 must also say that a delivery accepted before a secret renewal is still delivered after it; a disable cancels it |
| INV-25 "An update never removes what is in use" | Removing consent is allowed and cancels what waits, instead of being refused |
| INV-32 | A payload can show an app a user ID of someone who is not its member; that is the sender's doing |
| INV-33 | Two more kinds counted apart: sends, credits |
| INV-37, P-31 | Payloads, callback tokens and one more secret join what is never logged |
| A9, A10 | Receivers check callback tokens as documented or with the SDK; the `doorman-callbacks` client and scopes are as deployed |

New rules to write then: delivery only with consent; no charge without a job and no job without the charge; a refund
at most once; a balance never above capacity nor below zero but by `charge`; `delivering` is never dropped.

**The architecture profile.** Two new modules, `relay` (jobs, events, deliveries) and `credits`, need no change: the
profile already describes any module. No new library is needed.

- A new part, `worker/` (approved in principle, as above): what `web/` is for requests, for the dispatcher's loop. It
  calls the `relay` controller to claim, deliver and sweep, and decides nothing itself. Today only `web/` may drive a
  controller.
- One thing that needs no profile change but bends a habit **(call)**: to keep the take and the queueing in one transaction, the
  refill rule sits in `kernel/logic/` and the "lock, refill, take, write" step in `platform/sql/`, used by both
  modules' adapters. Everywhere else a module's adapter opens its own session.

**Deployment.** New tables (`balances`, `credit_keys`, `deliveries`, `publications`, `subscriptions`) join
`m0001_initial.py`. A new secret in `.env`. The `doorman-callbacks` client is in the realm file. Since 2026-12-06
`outcome_lines` joins them too. By ADR 0015 there is no migration file: it is a new table and no existing table
changed, so a database made before it needs nothing by hand; doorman creates the table at its next start, before the
dispatcher starts (`docs/guide/operators.md`, "Data made by an older version").

**No existing data to carry over.** There is no production deployment; the owner had the local data wiped on
2026-12-05, and a developer's realm is made again from the realm file. So these features have no backfill of scopes
for apps registered earlier, no "add, never overwrite" step for an existing realm, and no reading of definitions
stored before them. What already exists for other features stays as it is: the `members_only.py` one-time step, and
reading stored definitions that have no branding.

## Order of work

Each step ends with tests that pass and something that can be shown.

1. **Credits.** The refill rule as a table of cases per mode; the calls; the SDK; the rate limit; the ceiling. Proven
   on Postgres with many takes at once: the balance never goes below zero.
2. **The definition.** Endpoints, accepts, publishes; the SDK compares them.
3. **Callback tokens.** Realm file, scope at registration, `deliveries.verify`. Proven live: the six checks, and that
   an app cannot get such a token.
4. **Jobs.** Send, read, cancel, the dispatcher and its claim loop, retries, expiry, limits, the address checks. An app
   sends itself a job. Proven on Postgres with two dispatchers: a delivery is claimed once, no receiver has more than
   4 in flight, and a killed dispatcher's delivery is taken again within 60 seconds.
5. **Events.** Subscribe, unsubscribe, publish. Two apps.
6. **Where they meet.** `spend`, refunds, `pace`, disable and cut-off, the log lines.
7. **Rules and documents.** Proposed rules, the guide, the limits (`docs/guide/reference/http-api.md`) and "Several copies of doorman" (`docs/guide/operators.md`).

**Then the owner's standing process**, in this order: the full tests; an audit; `xarch check` and a review; the Lean 4
proofs; the full tests again. The wording of the new rules and of the rewordings listed above needs the owner's approval
before any proof of them is written. The existing Lean models in `docs/rules/lean/` will need new steps for what these features add
(sending, delivering, cancelling, taking and returning credits), not only new theorems.

## Left to the builder

Route and body shapes, table columns, file layout, error wording, the names of the new settings, whether the example
app shows a job.

## Questions for the owner

None is open. Answered on 2026-12-05: our own loop instead of PgQueuer; the rules and the profile may change (wording
still to be approved); a job waits in the receiver's queue; at most 1,000,000 balances per app. Decided when the
build plan was confirmed, 2026-12-05: a publish skips a subscriber whose queue is full and logs the skip.

Decided by the owner on 2026-12-06, after the build:

- **Storage.** A payload is removed as soon as its delivery reaches a final status, not 3 days later. The record is
  still kept 30 days.
- **What a publisher sees.** A publisher may see which apps got a copy: the delivery list and its log lines name
  receivers. The publish answer still gives only numbers.
- **Refunds.** A late refund to a balance that was deleted and made again under the same name lands in the new one,
  never above its capacity. Nothing was changed for it.

Answered by the owner on 2026-12-06, the twelve questions of `docs/rules/proposed.md`:

- **Kept as built** (ten): a publish's credits come back by the sweep; a short pace makes every delivery it paces
  wait together; a delivery put back after a lost lease is due at once; an attempt is 10 seconds for the call after
  at most 3 to look the name up; a `spend` above the capacity answers 402; the light calls are checked at the door
  only and counted with ordinary calls; doorman writes its own lines into both apps' log streams, and a skipped
  subscriber is told by such a line; withdrawn consent cancels by the next claim or sweep; while Keycloak does not
  answer a claim round ends there, and a refused token makes the receiver wait 60 seconds; the small differences
  between this design and the code are accepted as they are.
- **Changed** (two): consent is read again just before each post, not only once in the claim round ("Delivery"); a
  cancel and a publish that skips a subscriber answer without waiting on the log server, their lines stored with
  the change and written by the dispatcher ("How the features meet", "Lines the API does not write").
- **The small differences accepted**, so that this page is not read against the code: a send names up to 100 apps
  (50 is for the lists of a definition); only a call that went through is remembered under its `key`; expiry is the
  sweep's; an endpoint that cannot be called is a failed attempt, and only a name's first address is tried; a
  subscription whose publisher no longer lists the app stays and counts; the number waiting can pass a cap by the
  few deliveries that come back from an attempt; a sender disabled between the door and the send may be told 404
  where 401 was due; a disabled app keeps its callback scope; a dispatcher with no free thread claims nothing in
  that round; `deliveries.verify` allows no difference between clocks; the names of skipped subscribers are kept
  with the publication for 30 days and no route shows them.
