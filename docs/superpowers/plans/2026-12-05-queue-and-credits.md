# A Queue That Delivers, and Credits: Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Apps send jobs and publish events that doorman delivers by webhook to apps that declared they accept them,
and keep refilling balances of credits, with every route usable through the Python SDK.

**Architecture:** Two new modules, `credits` and `relay`, in the existing shape (domain, logic, ports, services,
controller, contract, adapters). The refill rule is pure (`kernel/logic/`); "lock, refill, take, write" is one step in
`platform/sql/` that both modules' adapters call inside their own transaction, so a charge and its job are one commit.
Deliveries are rows in Postgres claimed by a second process (`python -m app.bootstrap.dispatcher`) whose loop lives in
a new part, `worker/`, and only drives the `relay` controller.

**Tech Stack:** Python 3.15, FastAPI, SQLModel on psycopg (SQLite in tests), `httpx.Client`, PyJWT, Keycloak 26,
Postgres 18, Docker Compose; the SDK is async `httpx` + PyJWT. No new package.

**Spec:** `docs/superpowers/specs/2026-12-05-queue-and-credits-design.md` (approved 2026-12-05, proposals and calls
included). Its decisions are not reopened here; where this plan had to fill a hole or found a fault, it says so under
"Design gaps". The owner confirmed this plan on 2026-12-05, with one decision of their own (gap 2).

**Execution:** already decided: one implementing subagent per task, in order, and a fresh review of each task before
the next begins.

## Global Constraints

- Before any task is done: `uv run xarch check --strict`, `uv run ruff check`,
  `uv run ruff format --check app tests deploy examples` and `uv run pytest -q` pass. This is "the gate" below.
- No `#` comments in `app/` or `tests/` (docstrings only). No skipped, expected-to-fail or weakened test. Do not edit
  `tests/architecture/test_rules.py`.
- Run `uv run xarch where <path>` before creating a file; fix the code, not the check (`AGENTS.md`).
- The architecture profile (`architecture/doorman/doorman.yaml`) changes only in Task 12, and only by the `worker/`
  part written there. A task that finds it needs any other profile change stops and says so: that is the owner's to
  approve.
- No new Alembic revision: new tables join `app/bootstrap/migrations/m0001_initial.py`; `alembic check` stays clean.
  There is no production deployment and no data to keep.
- No new third-party package, in doorman or in the SDK (the SDK keeps `httpx` and `pyjwt[crypto]` only).
- The SDK stays framework-free and async. Every route has an SDK method, listed in
  `clients/python/src/doorman_client/routes.py`. Where the spec says a call takes one value or a list, the same
  function takes both.
- A list is checked whole first, counts once per entry against the limits, and stops at 100 entries (P-01, P-03, P-08).
- No payload, callback token, `doorman-callbacks` secret, or any other secret or token in a log line, an error or a
  `repr`.
- Do not read or print `.env` values or anything under the user's configuration folder. `deploy/*.py` read `.env`
  themselves, as they do today.
- Docs keep the existing short, plain style; `examples/notes` stays tiny and shows the library.
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.
- Other full gates, run where a task names them:
  - SDK: `(cd clients/python && uv run pytest -q && uv run ruff check)`
  - Docs: `uv run --group docs mkdocs build --strict`
  - Stack: `docker compose up -d --build`, then `uv run --project clients/python python deploy/e2e.py`,
    `uv run --project clients/python python deploy/sdk_e2e.py` and
    `docker compose exec doorman /srv/.venv/bin/alembic check`. The two scripts register apps: at most one run of each
    a minute.
- CI (`.github/workflows/ci.yml` and `docs.yml`) runs the gate, the SDK gate, the docs gate, the stack gates on a
  fresh Compose stack whose `.env` it fills from the names in `.env.example`, and every `docs/rules/lean/*.lean`.
  Each task ends with a "CI" line saying whether it needs anything changed there.

### Values from the spec, used by several tasks

| What | Value |
|---|---|
| Job, event and endpoint names | `[a-z][a-z0-9-]{0,39}` |
| Endpoints, job names, events, apps in one list | 10, 50, 50, 50 |
| Payload | any JSON value, at most 64 KiB (65,536 bytes) encoded; over it 413 |
| `max_wait` | 1 to 604,800 seconds; left out, 604,800 |
| `key` | up to 100 characters; remembered 24 hours |
| Attempts | 6; retries wait 10, 60, 300, 1,800, 7,200 seconds |
| One attempt | 2xx within 10 seconds (3 to connect); no redirect followed; body not read |
| Lease | 60 seconds |
| Waiting from one sender for one receiver / for one receiver in all | 1,000 / 10,000; over it a send is 429, and a publish skips that subscriber |
| In flight to one receiver / per dispatcher process | 4 / 20 |
| Loop pause, sweep | 1 second, 30 seconds |
| Payload kept after a final status / record kept | 3 days / 30 days |
| Subscriptions per app | 200 |
| Balance name | 1 to 200 characters, no control characters |
| Capacity and amounts | 1 to 1,000,000,000,000, whole numbers |
| `Steady(n, per=s)` | `s` from 1 to 31,536,000 seconds |
| Balances per app | 1,000,000 |
| Credit calls | 6,000 a minute per app, 12,000 per address, counted apart; a list counts once per balance |
| Sends and publishes | 600 a minute per app, counted apart; a list counts each target |
| Callback client, scope | `doorman-callbacks`; `callback-<app>`; 300-second tokens, reused until 60 seconds before the end |

### Decisions this plan makes (the spec left them to the builder)

- **Times.** A balance's refill clock is epoch **microseconds** (`BigInteger`); every delivery time is epoch
  **seconds**. The clock is the `Clock` port, as everywhere.
- **Routes.** Names of balances go in the body, never the path (they hold any character).
  `PUT /credits`, `POST /credits/take`, `/credits/give`, `/credits/charge`, `/credits/read`, `/credits/delete`,
  `GET /credits`; `POST /jobs`, `POST /events/{event}`, `PUT /subscriptions`, `POST /subscriptions/remove`,
  `GET /subscriptions`, `GET /deliveries/{id}`, `POST /deliveries/read`, `GET /deliveries`, `POST /deliveries/cancel`.
- **A short take answers 200** with `ok: false`; a short `spend` answers 402 with `Retry-After`.
- **A key is remembered only for a call that changed something.** A refused take or a refused send leaves no key, so
  the same key can succeed later.
- **A subscription names its event `<publisher>.<event>`** (neither part can hold a dot).
- **Settings.** `ALLOW_LOCAL_CALLBACKS` (both processes), `KEYCLOAK_CALLBACKS_SECRET` (dispatcher only), filled in
  Compose from `DOORMAN_CALLBACKS_SECRET` in `.env`.
- **The relay reads apps from the `apps` table** in its own adapter, as the log intake does (`DbSenders`).
- **Publication refunds are made by the sweep**, so they can be up to 30 seconds late; a job's refund is in the
  transaction of its status change.
- **`Steady` rounds the time a credit used up to the next microsecond**, so a balance never earns above its rate.
  `n` is 1 to 1,000,000,000,000.

### Design gaps (the owner confirmed each reading on 2026-12-05; gap 2 is the owner's own decision)

1. **A crashed dispatcher's rows can be stranded.** The claim loop lists only receivers with a *pending* delivery
   due, and puts back expired leases only for those receivers. A receiver whose only rows are the dead dispatcher's
   `delivering` rows is never visited, which contradicts "taken again when its lease ends, within 60 seconds".
   **Reading:** step 1 also lists receivers that have a `delivering` row past its lease (Task 9, `Queue.due`).
2. **A publish and the waiting caps.** The limits table said 429 over a cap, with no word on a publish; read
   literally, one subscriber with a full queue would refuse the publish for every subscriber. **Decided by the owner,
   2026-12-05** (now in the spec): only the subscriber whose queue is full is skipped, the others get their copies,
   and the skip is logged so it does not fail silently; dead-lettering is for later. The spec's calls that go with
   it: the publisher is told `.skipped`, a number; the log line goes to the publisher's and the skipped subscriber's
   log streams, without the payload; a publish that made no copy, every subscriber skipped included, charges nothing.
3. **A subscription whose endpoint is later removed.** Only `accepts` blocks an endpoint's removal. **Reading:** the
   update is allowed; a publish makes no copy for it and a waiting copy is cancelled, as when consent is withdrawn.
4. **`ALLOW_LOCAL_CALLBACKS` "like `ALLOW_LOCAL_REDIRECTS`".** That one allows only `http://localhost`, which a
   dispatcher in a container cannot use to reach an app. **Reading:** when set, an endpoint may be plain HTTP on any
   host, and the resolved-address check is skipped.
5. **"A name inside doorman's network".** **Reading:** a host ending in `.internal`, `.local`, `.localhost`, `.lan`
   or `.home.arpa`; single-word hosts and IP addresses are refused already, and the address check at each attempt is
   the real guard.
6. **"A disable cancels it" (INV-10).** Nothing calls the queue at the moment of a disable: the claim never delivers
   a disabled sender's job, and the sweep cancels and refunds it within 30 seconds. The rule wording (Task 17) says so.
7. **No per-address number for sends.** **Reading:** 1,200 a minute, counted apart, as for other calls.
8. **The `worker/` part needs a test tier.** **Reading:** `rendering`, the tier `web/` uses (a fake controller,
   injected); tried on a copy of the tree, `xarch check --strict` passes with no other profile change. The tier's own
   wording, which speaks of pages, is left as it is.
9. **The local realm must be made again** for the `doorman-callbacks` client (the realm file is read only on empty
   data): Task 7 runs `docker compose down -v`, which deletes local data, as the spec's "No existing data to carry
   over" allows.

## Review Focus

- **The same `key` sent twice at the same moment** (a client retry racing its first try): one set of jobs, one
  charge, one take; the second caller gets the first answer, never a 500.
- **A payload of non-ASCII text**: its size is its encoded bytes, it is not re-escaped past the limit, and the
  receiver gets exactly the value sent.
- **A balance name with `/`, `%`, `_`, spaces or non-Latin letters**: every call works on it, and `list(prefix=)`
  treats `%` and `_` as plain characters.
- **`deliveries.verify` given a web framework's headers** (any case of `authorization`, `bearer` in lower case, the
  header missing, the body as `bytes` or `str`): `Unauthenticated`, never a `KeyError` or `TypeError`.
- **A clock that reads earlier than the stored refill time** (two processes a moment apart): nothing is earned,
  nothing is lost, nothing raises.

## File Structure

| File | Responsibility |
|---|---|
| `app/kernel/logic/refill.py` | The refill rule, pure |
| `app/platform/sql/tables/credits.py`, `tables/relay.py` | `BalanceRow`, `CreditKeyRow`; `DeliveryRow`, `PublicationRow`, `SubscriptionRow` |
| `app/platform/sql/transaction.py` | One session, one commit; a database failure is `Unavailable` |
| `app/platform/sql/locks.py` (grown) | Transaction and session advisory locks that never wait |
| `app/platform/sql/balances.py` | Lock, refill, take / give / charge, write; remembered keys |
| `app/platform/callbacks.py` | Callback tokens from Keycloak; the webhook `POST` to a checked address |
| `app/modules/credits/` | Balances: rules, `Balances` port, `BalanceService`, `CreditsController`, `DbBalances` |
| `app/modules/relay/` | Jobs, events, deliveries: `Peer`, `Address`, the delivery rules; `SendingService`, `SubscriptionService`, `DispatchService`; `RelayController`; `DbQueue`, `DbPeers`, `DbSubscriptions`, `KeycloakCallbackTokens`, `HttpCallbacks`, `LokiOutcomes` |
| `app/modules/apps/domain/published.py` (grown) | `Endpoint`, `Accept`, and the three new parts of `Definition` |
| `app/web/routes/credits.py`, `routes/relay.py` | The new routes |
| `app/worker/dispatcher.py` | The dispatcher's loop and threads; decides nothing |
| `app/bootstrap/dispatcher.py` | Starts the dispatcher process |
| `clients/python/src/doorman_client/credits.py`, `jobs.py`, `deliveries.py` | `Credits`; `Jobs`, `Events`; `Deliveries` with `verify` |
| `deploy/keycloak/doorman-realm.json`, `compose.yaml`, `.env.example` | The `doorman-callbacks` client, its secret, the `dispatcher` service |
| `docs/rules/proposed.md`, `docs/guide/guide/credits.md`, `docs/guide/guide/jobs-and-events.md` | Rule wording for approval; the guide |

Tests mirror the code (`tests/kernel/logic/`, `tests/modules/<module>/...`, `tests/web/routes/`, `tests/worker/`),
fakes are in `tests/fakes/credits.py` and `tests/fakes/relay.py`, and each `*Result` union has one table test,
`tests/modules/<module>/application/test_<name>.py`, with a row per variant (the `scenario-coverage` guard).

---

## Part 1: Credits

### Task 1: The refill rule

**Files:**
- Create: `app/kernel/logic/refill.py`
- Test: `tests/kernel/logic/test_refill.py`

**Interfaces:**
- Produces:
  ```python
  NEVER, STEADY, DAILY, WEEKLY, MONTHLY = "never", "steady", "daily", "weekly", "monthly"
  MICRO = 1_000_000

  @dataclass(frozen=True)
  class Refill:
      mode: str = NEVER
      amount: int = 0      # Steady's n
      per: int = 0         # Steady's s, in seconds

  def refilled(amount: int, capacity: int, refill: Refill, at: int, now: int) -> tuple[int, int]
  def wait_for(amount: int, wanted: int, capacity: int, refill: Refill, at: int, now: int) -> int | None
  def resettled(amount: int, capacity: int, refill: Refill, at: int, now: int,
                new_capacity: int, new_refill: Refill) -> tuple[int, int]
  ```
  `at` and `now` are epoch microseconds. `refilled` returns the amount as of `now` and the new refill clock.
  `wait_for` returns whole seconds (rounded up, at least 1) until the amount reaches `wanted`, or `None` if it never
  will by itself. `resettled` is `create` on a balance that exists.

- [ ] **Step 1: Write the failing tests**, one table per function. `HOUR = 3600`, `T = 1_767_225_600 * MICRO`
  (2026-01-01 00:00 UTC, a Thursday), `s(n) = n * MICRO`.

  `test_refilled` rows `(amount, capacity, refill, at, now) -> (amount, at)`:

  ```python
  (5, 100, Refill(), T, T + s(9999))                         -> (5, T)                    "never adds nothing"
  (0, 100, Refill(STEADY, 100, HOUR), T, T + s(36))          -> (1, T + s(36))            "one credit every 36 seconds"
  (0, 100, Refill(STEADY, 100, HOUR), T, T + s(35))          -> (0, T)                    "time not yet a credit is kept"
  (0, 100, Refill(STEADY, 100, HOUR), T, T + s(71))          -> (1, T + s(36))            "the rest is kept after a credit"
  (99, 100, Refill(STEADY, 100, HOUR), T, T + s(7200))       -> (100, T + s(7200))        "stops at capacity and banks no time"
  (100, 100, Refill(STEADY, 100, HOUR), T, T + s(7200))      -> (100, T + s(7200))        "a full balance earns nothing"
  (-3, 100, Refill(STEADY, 100, HOUR), T, T + s(72))         -> (-1, T + s(72))           "steady pays a debt off"
  (0, 10, Refill(STEADY, 3, 1), T, T + 1_000_000)            -> (3, T + 1_000_000)        "n that does not divide the second"
  (0, 10, Refill(STEADY, 3, 1), T, T + 400_000)              -> (1, T + 333_334)          "time used is rounded up"
  (5, 100, Refill(STEADY, 100, HOUR), T, T - s(10))          -> (5, T)                    "a clock that reads earlier changes nothing"
  (5, 100, Refill(DAILY), T - s(1), T)                       -> (100, T)                  "midnight UTC fills it"
  (5, 100, Refill(DAILY), T, T + s(86399))                   -> (5, T)                    "the same day does not"
  (-7, 100, Refill(DAILY), T - s(1), T + s(5))               -> (100, T + s(5))           "a reset wipes a debt"
  (5, 100, Refill(WEEKLY), T, T + s(4 * 86400))              -> (100, T + s(4 * 86400))   "Monday 2026-01-05 00:00"
  (5, 100, Refill(WEEKLY), T, T + s(4 * 86400) - 1)          -> (5, T)                    "Sunday night does not"
  (5, 100, Refill(MONTHLY), T + s(30 * 86400), T + s(31 * 86400))   -> (100, T + s(31 * 86400))   "the 1st of February"
  (5, 100, Refill(MONTHLY), T + s(58 * 86400), T + s(59 * 86400))   -> (100, T + s(59 * 86400))   "the 1st of March 2026, after 28 days"
  ```

  `test_wait_for` rows `(amount, wanted, capacity, refill, at, now) -> seconds`:
  `(0, 3, 100, Refill(), T, T) -> None`; `(0, 3, 100, Refill(STEADY, 100, HOUR), T, T) -> 108`;
  `(0, 1, 100, Refill(STEADY, 100, HOUR), T, T + s(35)) -> 1`; `(-5, 1, 100, Refill(STEADY, 100, HOUR), T, T) -> 216`;
  `(0, 3, 100, Refill(DAILY), T, T + s(10)) -> 86390`; `(0, 3, 100, Refill(MONTHLY), T, T) -> 2678400`;
  `(0, 101, 100, Refill(STEADY, 100, HOUR), T, T) -> None`.

  `test_resettled` rows, old settings `(100, Refill(STEADY, 100, HOUR))`, `at = T`, `now = T + s(360)`:
  same settings, amount 40 `-> (40, T)` ("nothing at all"); capacity 200 `-> (50, now)` ("refill earned first, then
  the clock starts now"); capacity 30 `-> (30, now)` ("cut to the new capacity"); new refill `Refill()` and amount
  `-9` `-> (1, now)`; from `Refill()` with amount `-9` to capacity 50 `-> (-9, now)` ("a debt is kept").

- [ ] **Step 2: Run them and see them fail**

  Run: `uv run pytest tests/kernel/logic/test_refill.py -q`
  Expected: FAIL, `ModuleNotFoundError: app.kernel.logic.refill`

- [ ] **Step 3: Implement the three functions.** The arithmetic the tests do not fully pin:

  ```python
  def _steady(amount, capacity, refill, at, now):
      if now <= at:
          return amount, at
      if amount >= capacity:
          return amount, now
      earned = (now - at) * refill.amount // (refill.per * MICRO)
      if amount + earned >= capacity:
          return capacity, now
      return amount + earned, at + -(-earned * refill.per * MICRO // refill.amount)
  ```

  A reset mode fills to capacity, and sets the clock to `now`, when the latest boundary at or before `now` (00:00 UTC
  of the day, of that week's Monday, of the month's 1st, from `datetime.fromtimestamp(now // MICRO, UTC)`) is after
  `at`; otherwise nothing changes. `resettled` with equal settings returns `(amount, at)` untouched; otherwise
  `refilled` under the old settings, `min` with the new capacity, clock `now`.

- [ ] **Step 4: Run them and see them pass**, then the gate.
- [ ] **Step 5: Commit** `feat: the refill rule for credits`

CI: nothing new.

### Task 2: The credits module, over fakes

**Files:**
- Create: `app/modules/credits/` (`domain/published.py`, `domain/errors.py`, `domain/rules.py`,
  `application/ports/balances.py`, `application/services/balance_service.py`, `application/controller.py`,
  `contract/__init__.py`, `contract/commands.py`, `contract/results.py`, the `__init__.py` files)
- Create: `tests/fakes/credits.py`, `tests/modules/credits/builders.py`, `tests/modules/credits/application/helpers.py`
- Test: `tests/modules/credits/domain/test_rules.py`, and in `tests/modules/credits/application/`:
  `test_create_balances.py`, `test_take_credits.py`, `test_give_credits.py`, `test_charge_credits.py`,
  `test_read_balances.py`, `test_list_balances.py`, `test_delete_balances.py`

**Interfaces:**
- Consumes: `Refill`, `refilled`, `wait_for`, `resettled` (Task 1); `Clock`; `Unavailable`.
- Produces:
  ```python
  # domain/published.py (re-exported by contract)
  MOST_ENTRIES, MOST_BALANCES, MOST_A_PAGE = 100, 1_000_000, 100
  @dataclass(frozen=True)
  class Balance: name: str; amount: int; capacity: int; refill: Refill
  @dataclass(frozen=True)
  class Answer: ok: bool; left: Mapping[str, int]; retry_after: int | None = None

  # domain/rules.py: each raises BalanceInvalid(reason)
  def check_names(names: Sequence[str]) -> None          # 1..100, each 1..200 characters, no control characters
  def check_settings(capacity: int, refill: Refill, start: int | None) -> None
  def check_amounts(amounts: Mapping[str, int]) -> None   # 1..100 entries, each a whole number 1..10**12, not a bool
  def check_key(key: str | None) -> None                  # up to 100 characters

  # domain/errors.py
  BalanceInvalid, BalanceMissing(names: tuple[str, ...]), OverCapacity(names), TooManyBalances

  # application/ports/balances.py
  class Balances(Protocol):
      def create(self, app: str, names: tuple[str, ...], capacity: int, refill: Refill, start: int | None, now: int) -> None
      def move(self, app: str, kind: str, amounts: Mapping[str, int], key: str | None, now: int) -> Answer
      def read(self, app: str, names: tuple[str, ...], now: int) -> tuple[Balance, ...]
      def page(self, app: str, prefix: str, after: str | None, now: int) -> tuple[Balance, ...]
      def delete(self, app: str, names: tuple[str, ...]) -> None
  ```
  `kind` is `"take"`, `"give"` or `"charge"`; `now` is epoch microseconds. `create` raises `TooManyBalances`; `move`
  and `read` raise `BalanceMissing`; a take of more than a capacity raises `OverCapacity`. `page` returns up to
  `MOST_A_PAGE + 1` balances in name order, so the service can tell whether there is a next page.

  Commands (each with `app: str`): `CreateBalances(app, names, capacity, refill, start=None)`,
  `TakeCredits(app, amounts, key=None)`, `GiveCredits(...)`, `ChargeCredits(...)`, `ReadBalances(app, names)`,
  `ListBalances(app, prefix="", after=None)`, `DeleteBalances(app, names)`.

  Results:
  ```python
  CreateBalancesResult = Created | Rejected | Full | Unreachable
  TakeCreditsResult    = Taken | Short | Missing | Rejected | Unreachable     # Taken(left), Short(left, retry_after)
  GiveCreditsResult    = Given | Missing | Rejected | Unreachable             # Given(left)
  ChargeCreditsResult  = Charged | Missing | Rejected | Unreachable           # Charged(left)
  ReadBalancesResult   = BalancesRead | Missing | Rejected | Unreachable      # BalancesRead(balances)
  ListBalancesResult   = BalancesListed | Rejected | Unreachable              # BalancesListed(balances, next)
  DeleteBalancesResult = Deleted | Rejected | Unreachable
  ```
  `Missing(names)`, `Rejected(reason)`, `Full(reason)`. `CreditsController(balances: BalanceService)` has one method
  per command: `create`, `take`, `give`, `charge`, `read`, `list`, `delete`.

- [ ] **Step 1: Write `FakeBalances`** (`tests/fakes/credits.py`): it keeps `{(app, name): [amount, capacity, refill, at]}`
  and remembered keys, and does what the port says using Task 1's functions: a take is all or nothing, a give stops
  at capacity, a charge may go below zero, a key seen before returns its first answer. `down=True` raises
  `Unavailable` from every method.

- [ ] **Step 2: Write the failing table tests.** `controller(balances=..., now=NOW, down=False)` in `helpers.py`;
  `a_balance(name="ai", amount=10, capacity=10, refill=Refill())` in `builders.py`. Rows that carry the spec's values:

  ```python
  # test_take_credits.py
  (dict(balances=[a_balance(amount=10)]), TakeCredits("billing", {"ai": 3}), Taken({"ai": 7}))                       "enough"
  (dict(balances=[a_balance(amount=2)]),  TakeCredits("billing", {"ai": 3}), Short({"ai": 2}, None))                 "short, never refills"
  (dict(balances=[a_balance(amount=0, capacity=100, refill=Refill(STEADY, 100, 3600))]),
                                          TakeCredits("billing", {"ai": 3}), Short({"ai": 0}, 108))                  "short says when"
  (dict(balances=[a_balance("a", 5), a_balance("b", 0)]), TakeCredits("billing", {"a": 1, "b": 1}), Short({"a": 5, "b": 0}, None))  "a list is all or nothing"
  (dict(balances=[a_balance(amount=-4)]), TakeCredits("billing", {"ai": 1}), Short({"ai": -4}, None))                "a debt refuses every take"
  (dict(),                                TakeCredits("billing", {"ia": 1}), Missing(("ia",)))                       "a misspelled name is not an empty balance"
  (dict(balances=[a_balance(capacity=10)]), TakeCredits("billing", {"ai": 11}), Rejected(...))                       "more than the capacity"
  (dict(balances=[a_balance()]),          TakeCredits("billing", {"ai": 0}), Rejected(...))                          "zero is not an amount"
  (dict(balances=[a_balance()]),          TakeCredits("billing", {"ai": True}), Rejected(...))                       "a bool is not an amount"
  (dict(balances=[a_balance()]),          TakeCredits("billing", {f"n{i}": 1 for i in range(101)}), Rejected(...))   "over 100 entries"
  (dict(down=True),                       TakeCredits("billing", {"ai": 1}), Unreachable())                          "the database is down"
  ```
  Beside the table: `test_the_same_key_returns_the_first_answer_and_takes_nothing_more` (two takes with `key="k"`:
  both `Taken({"ai": 7})`, and a `ReadBalances` then shows 7); `test_a_refused_take_leaves_no_key` (short with
  `key="k"`, then a give, then the same take succeeds); `test_another_app_s_balance_of_the_same_name_is_untouched`.

  `test_give_credits.py`: `Given({"ai": 10})` for a give of 5 to 8 of 10 ("never above capacity"); missing; rejected;
  unreachable. `test_charge_credits.py`: `Charged({"ai": -30})` for a charge of 40 on 10 ("may go below zero");
  missing; rejected; unreachable.

  `test_create_balances.py`: new and full (`BalancesRead` shows `amount == capacity`); `start=3` begins at 3;
  `start=11` on capacity 10 `Rejected`; an existing balance keeps its amount and ignores `start`; the six cases of
  the spec's "`create` on a balance that exists" table read back through `ReadBalances`; `Full(...)` when the fake
  says the ceiling is reached; capacity `0` and `10**12 + 1`, `Refill(STEADY, 0, 60)`, `Refill(STEADY, 1, 0)`,
  `Refill(STEADY, 1, 31_536_001)`, `Refill("hourly")`, a name of 201 characters, a name holding `"\n"`: each
  `Rejected`; unreachable.

  `test_read_balances.py`: the amount "as of now" (a steady balance read 36 seconds later shows 1 more); missing;
  rejected; unreachable. `test_list_balances.py`: 100 a page with `next` the last name when a 101st exists, `prefix`
  filters, `after` continues; rejected (a prefix over 200 characters); unreachable. `test_delete_balances.py`:
  deleted; a missing name is `Deleted` too; rejected; unreachable.

  `test_rules.py`: the bounds above as one table of `(call, raises)`.

- [ ] **Step 3: Run them and see them fail** (`uv run pytest tests/modules/credits -q`; expected: import errors).
- [ ] **Step 4: Implement the domain, port, service, controller and contract.** The service checks with
  `domain/rules.py`, reads `now` from the clock as microseconds
  (`int(clock.now().timestamp()) * MICRO + clock.now().microsecond`, read once), and calls the port; the controller
  maps `BalanceInvalid` → `Rejected`, `BalanceMissing` → `Missing`, `OverCapacity` → `Rejected`,
  `TooManyBalances` → `Full`, `Unavailable` → `Unreachable`.
- [ ] **Step 5: Run them and see them pass**, then the gate.
- [ ] **Step 6: Commit** `feat: the credits module`

CI: nothing new.

### Task 3: Credits in the database

**Files:**
- Create: `app/platform/sql/tables/credits.py`, `app/platform/sql/transaction.py`, `app/platform/sql/balances.py`,
  `app/modules/credits/adapters/db_balances.py`
- Modify: `app/platform/sql/locks.py`, `app/bootstrap/migrations/m0001_initial.py` (`TABLES`),
  `app/bootstrap/wiring.py`, `app/bootstrap/app.py` (`web.state.credits`)
- Test: `tests/modules/credits/adapters/test_db_balances.py`

**Interfaces:**
- Consumes: Task 1; `Balances`, `Balance`, `Answer`, the errors (Task 2).
- Produces:
  ```python
  # tables/credits.py
  class BalanceRow:    # "balances": app (pk), name (pk), amount, capacity, refill_amount, refill_per, at: BigInteger; mode: str
  class CreditKeyRow:  # "credit_keys": app (pk), key (pk), answer: JSON, at: BigInteger (epoch seconds, indexed)

  # transaction.py
  def transaction(engine: Engine) -> AbstractContextManager[Session]   # commits on exit; a database failure raises Unavailable

  # locks.py
  def xact_lock(session: Session, key: str) -> None          # pg_advisory_xact_lock; nothing on SQLite
  def try_xact_lock(session: Session, key: str) -> bool      # pg_try_advisory_xact_lock; True on SQLite
  def holding(engine: Engine, key: str) -> AbstractContextManager[bool]   # pg_try_advisory_lock on its own connection, released on exit; True on SQLite

  # balances.py
  @dataclass(frozen=True)
  class Moved: ok: bool; left: dict[str, int]; missing: tuple[str, ...] = (); over: tuple[str, ...] = (); retry_after: int | None = None
  def take(session: Session, app: str, amounts: Mapping[str, int], now: int, *, skip_missing: bool = False) -> Moved
  def give(session: Session, app: str, amounts: Mapping[str, int], now: int, *, skip_missing: bool = False) -> Moved
  def charge(session: Session, app: str, amounts: Mapping[str, int], now: int) -> Moved
  def remembered(session: Session, app: str, key: str, now: int) -> dict | None      # an answer under 24 hours old
  def remember(session: Session, app: str, key: str, answer: dict, now: int) -> bool  # False when the key was just taken by another
  def forget_keys(session: Session, before: int) -> None
  ```
  The three moves select the named rows `FOR UPDATE` in name order, refill each with `refilled`, and write only when
  the move goes through. With `skip_missing`, names that have no balance are left out of `left`; without it, they are
  returned in `missing` and nothing changes. `take` returns `over` for an amount above a capacity, and for a short
  take `retry_after` is the longest `wait_for`, `None` if any is `None`. `now` is microseconds for the moves and
  seconds for the keys.
  `DbBalances(engine)` implements `Balances`; `build(...)` returns the `CreditsController` as a fourth value.

- [ ] **Step 1: Write the failing adapter tests** on `open_engine("sqlite://")` with `SQLModel.metadata.create_all`:
  - `test_a_take_is_all_or_nothing_across_balances`: `a` holds 5, `b` holds 0; take `{"a": 1, "b": 1}` is not ok and
    both rows are unchanged.
  - `test_refill_is_written_with_the_take`: steady 100 an hour, amount 0 at `T`; a take of 1 at `T + 36 s` leaves
    amount 0 and `at == T + 36 s`.
  - `test_a_give_stops_at_capacity_and_a_charge_goes_below_zero`.
  - `test_the_same_key_changes_nothing_the_second_time`, and
    `test_two_apps_may_use_the_same_key_and_the_same_name`.
  - `test_a_key_taken_by_another_request_first_returns_that_answer` (Review Focus): `remember` is made to return
    `False` once (a stub session step); `move` then answers what `remembered` holds and the balance moved once.
  - `test_create_keeps_an_existing_amount_and_counts_only_new_balances`: with the ceiling patched to 2, creating
    `["a", "b"]` twice passes and `["c"]` raises `TooManyBalances`.
  - `test_names_with_odd_characters_and_literal_prefixes` (Review Focus): names `"a/b"`, `"50%_off"`, `"ação 1"`,
    `"50x1off"`; each is created, taken from, read and deleted; `page(prefix="50%_")` returns only `"50%_off"`.
  - `test_a_page_is_in_name_order_after_a_name`.
  - `test_a_database_that_does_not_answer_is_unavailable`: a `transaction` on an engine whose connection raises
    `OperationalError` raises `Unavailable`.

- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement the tables, `transaction`, the lock helpers and `platform/sql/balances.py`.** A prefix is
  matched with `startswith(prefix, autoescape=True)`. `remember` inserts with "on conflict do nothing" and says
  whether a row was written.
- [ ] **Step 4: Implement `DbBalances`.** One `transaction` per call. `move`: look the key up; run the move; on a move
  that changed something, `remember` the answer, and if another request took the key first, roll back and return its
  answer. `create`: when any name is new, take `xact_lock(session, f"balances:{app}")`, count the app's rows and
  refuse past `MOST_BALANCES`; an existing row goes through `resettled`. Translate `Moved.missing` and `Moved.over`
  to `BalanceMissing` and `OverCapacity`.
- [ ] **Step 5: Add both tables to `TABLES`, wire the controller**, run the tests and the gate.
- [ ] **Step 6: Commit** `feat: balances in Postgres`

CI: nothing new.

### Task 4: The credits routes and their limit

**Files:**
- Create: `app/web/routes/credits.py`
- Modify: `app/web/dependencies.py`, `app/bootstrap/app.py` (router), `tests/web/conftest.py`,
  `tests/web/routes/test_sdk_coverage.py` (`ROUTERS`), `clients/python/src/doorman_client/routes.py`
- Test: `tests/web/routes/test_credits.py`, `tests/web/test_dependencies.py`

**Interfaces:**
- Consumes: `CreditsController` and its contract (Task 2).
- Produces:
  ```python
  # dependencies.py
  CREDITS_PER_APP, CREDITS_PER_ADDRESS = 6000, 12000
  def credits_controller(request: Request) -> CreditsController
  def crediting_app(...) -> Admitted                     # _admit(..., "credits-", CREDITS_PER_ADDRESS, CREDITS_PER_APP)
  def per_entry(request, apps, app: str, kind: str, entries: int, per_app: int, per_address: int) -> None
  ```
  `per_entry` counts `entries - 1` more against `{kind}app:{app}` and `{kind}ip:{address}`, refused whole and given
  back over a limit; `per_change` becomes `per_entry(request, apps, app, "", changes, PER_APP, PER_ADDRESS)`.

  | Route | Body | Answer |
  |---|---|---|
  | `PUT /credits` | `{"names": [..], "capacity": n, "refill": {"mode", "amount"?, "per"?}, "start": n?}` | 204 |
  | `POST /credits/take` | `{"amounts": {name: n}, "key": text?}` | 200 `{"ok", "left": {name: n}, "retry_after"}` |
  | `POST /credits/give`, `/credits/charge` | the same | 200 `{"left": {name: n}}` |
  | `POST /credits/read` | `{"names": [..]}` | 200 `{"balances": [{"name", "amount", "capacity", "refill"}]}` |
  | `GET /credits?prefix=&after=` | | 200 `{"balances": [..], "next": name or null}` |
  | `POST /credits/delete` | `{"names": [..]}` | 204 |

  `Missing` is 404 naming the balances, `Rejected` 422, `Full` 422 with "An app may hold 1,000,000 balances at
  most.", `Unreachable` 503. Bodies forbid unknown fields; lists and maps hold at most 100 entries.

- [ ] **Step 1: Write the failing rendering tests** (fake controller from `client(credits=...)`): one table of
  `(result, shown)` per route; `test_a_short_take_is_an_answer_not_an_error` (`Short({"ai": 2}, 108)` shows
  `{"ok": false, "left": {"ai": 2}, "retry_after": 108}`); `test_credit_calls_are_counted_apart_at_6000_a_minute`
  (the throttle keys are `credits-ip:…` with 12000 and `credits-app:billing` with 6000);
  `test_a_list_counts_once_for_each_balance` (three names: one more throttle call with `amount=2` on each key);
  `test_the_caller_is_the_app_the_token_names` (a body field `app` is refused as unknown).
- [ ] **Step 2: Run them and see them fail.**
- [ ] **Step 3: Implement the routes and dependencies; add the seven routes to the SDK's `ROUTES`** as
  `Credits.create`, `Credits.take`, `Credits.give`, `Credits.charge`, `Credits.read`, `Credits.list`,
  `Credits.delete` (the SDK's own test of the table fails until Task 5; run only doorman's gate here).
- [ ] **Step 4: Run the gate.**
- [ ] **Step 5: Commit** `feat: the credits routes`

CI: nothing new.

### Task 5: Credits in the SDK, proven on Postgres

**Files:**
- Create: `clients/python/src/doorman_client/credits.py`, `clients/python/tests/test_credits.py`
- Modify: `clients/python/src/doorman_client/client.py` (`self.credits`), `__init__.py`,
  `clients/python/tests/test_calls.py` (`APP_CALLS` rows), `deploy/e2e.py`, `deploy/sdk_e2e.py`,
  `docs/guide/reference/python-client.md` (table row, limits row, `:::` entries)

**Interfaces:**
- Consumes: the routes of Task 4.
- Produces (all exported from `doorman_client`):
  ```python
  MINUTE, HOUR, DAY, WEEK = 60, 3600, 86400, 604800
  DAILY, WEEKLY, MONTHLY = "daily", "weekly", "monthly"
  class Never; class Steady(amount: int, per: int); class Reset(every: str)        # frozen dataclasses
  @dataclass(frozen=True) class Balance: name: str; amount: int; capacity: int; refill: Never | Steady | Reset
  @dataclass(frozen=True) class Take: ok: bool; left: int | dict[str, int]; retry_after: int | None

  class Credits:
      async def create(self, name: str | Iterable[str], *, capacity: int, refill: Never | Steady | Reset = Never(), start: int | None = None) -> None
      async def take(self, name: str | Iterable[str] | Mapping[str, int], amount: int = 1, *, key: str | None = None) -> Take
      async def give(self, name: str | Iterable[str] | Mapping[str, int], amount: int | None = None, *, key: str | None = None) -> None
      async def charge(self, name: str | Iterable[str] | Mapping[str, int], amount: int | None = None, *, key: str | None = None) -> None
      async def read(self, name: str | Iterable[str]) -> Balance | list[Balance]
      async def list(self, *, prefix: str = "", after: str | None = None) -> list[Balance]
      async def delete(self, name: str | Iterable[str]) -> None
  ```
  One name gives `Take.left` as a number; a list or a mapping gives it per name. A list of names uses `amount` for
  each. `give` and `charge` need an amount unless given a mapping (`ValueError` otherwise). More than 100 entries is
  a `ValueError` before anything is sent (`within`).

- [ ] **Step 1: Write the failing SDK tests**: a row in `APP_CALLS` for each of the seven routes with the exact body
  sent; `test_one_name_answers_a_number_and_a_list_answers_each`; `test_a_name_is_text_never_a_list_of_its_characters`;
  `test_refill_modes_go_and_come_back_as_given` (`Steady(100, per=HOUR)` is sent as
  `{"mode": "steady", "amount": 100, "per": 3600}` and read back equal); `test_a_missing_balance_is_a_404_error_not_a_no`.
- [ ] **Step 2: Run them and see them fail**, implement `credits.py`, run the SDK gate.
- [ ] **Step 3: Add the Postgres proof to `deploy/e2e.py`** (a function `credits_hold(app)` called from `main`):
  - create `e2e:<run>` with capacity 50 and `Never()`; 200 `take` calls at once (`asyncio.gather`): exactly 50 are
    `ok`, and `read` shows 0;
  - 20 `charge` calls of 3 at once on a balance of 10: `read` shows -50, and a `take` is not `ok`;
  - `create` again with the same settings leaves the amount; with capacity 5 on an amount of 8, `read` shows 5;
  - a take with `key` sent 10 times at once took once;
  - a second app cannot read, take from or delete the first app's balance (404), and its own balance of the same
    name is separate.
- [ ] **Step 4: Add every `Credits` method to `deploy/sdk_e2e.py`**, one `expect` each.
- [ ] **Step 5: Run the stack gates and the docs gate.**
- [ ] **Step 6: Commit** `feat: credits in the SDK`

CI: no workflow change; its live job now runs the credits proof inside `deploy/e2e.py`.

---

## Part 2: The definition and callback tokens

### Task 6: Endpoints, accepts and publishes in the definition

**Files:**
- Modify: `app/modules/apps/domain/published.py`, `app/modules/apps/contract/__init__.py`,
  `app/modules/apps/adapters/db_app_repo.py`, `app/modules/apps/application/services/registration_service.py`,
  `app/web/routes/registration.py`, `app/bootstrap/settings.py`, `app/bootstrap/wiring.py`, `compose.yaml`
  (`ALLOW_LOCAL_CALLBACKS: "true"` on `doorman`), `clients/python/src/doorman_client/definition.py`, `__init__.py`
- Test: `tests/modules/apps/domain/test_definition.py`, `tests/modules/apps/adapters/test_db_repos.py`,
  `tests/modules/apps/application/test_update.py`, `tests/web/routes/test_registration.py`,
  `clients/python/tests/test_calls.py` (or a new `test_definition.py`), `deploy/sdk_e2e.py`

**Interfaces:**
- Produces, server side:
  ```python
  @dataclass(frozen=True) class Endpoint: url: str; pace: str | None = None
  @dataclass(frozen=True) class Accept: endpoint: str; from_apps: tuple[str, ...] = ()
  # Definition gains:
  endpoints: Mapping[str, Endpoint] = {}; accepts: Mapping[str, Accept] = {}; publishes: Mapping[str, tuple[str, ...]] = {}
  def check(self, allow_local: bool, allow_local_callbacks: bool = False) -> None
  RELAY_NAME = re.compile(r"[a-z][a-z0-9-]{0,39}"); MOST_ENDPOINTS, MOST_JOBS, MOST_EVENTS, MOST_LISTED = 10, 50, 50, 50
  ```
  `Settings.allow_local_callbacks` (`ALLOW_LOCAL_CALLBACKS`, default false); `RegistrationService` takes it after
  `allow_local`.
- Wire shape, stored shape and `GET /apps/self`:
  `"endpoints": {"jobs": {"url": "...", "pace": null}}`,
  `"accepts": {"print-label": {"endpoint": "jobs", "from_apps": []}}`, `"publishes": {"order-shipped": ["crm"]}`.
- Produces, SDK: `Endpoint(url, pace=None)`, `Accept(endpoint, from_apps=())`; `Definition(endpoints=, accepts=,
  publishes=)` takes a plain URL for an endpoint and a plain endpoint name for an accept, and normalises both;
  `to_json`, `from_json` and equality cover the three parts (order of lists does not count).

- [ ] **Step 1: Write the failing domain rows** (`check(False)` unless said), each `InvalidDefinition`:
  11 endpoints; an endpoint named `Jobs`, `1x`, or 41 characters; `http://shop.example/h`; `https://10.0.0.5/h`;
  `https://[::1]/h`; `https://shop/h`; `https://shop.internal/h`; `https://shop.example/h#x`; a URL of 256
  characters; a `pace` of 201 characters; 51 job names; an accept pointing at an endpoint that is not declared; 51
  apps in `from_apps`; `from_apps=("Not A Name",)`; 51 events; an event listing 51 apps. Passing:
  `https://shop.example:8443/hooks/jobs?x=1`; an accept with no `from_apps`; `from_apps` naming an app that does not
  exist; with `check(False, True)`, `http://notes:9100/hooks/jobs`.
- [ ] **Step 2: Write the failing tests around it**: the repo stores and reads back the three parts
  (`test_db_repos.py`); `test_update` rows "an update that removes an endpoint an accept still names is invalid" and
  "an update that removes a job name, an event or a listed app is taken"; the route refuses unknown fields
  `endpoints.jobs.address` and `accepts.refund.from` and reads back what was sent; SDK: the example of the spec's
  "What an app declares" goes out in the wire shape above and two definitions that differ only in list order are
  equal.
- [ ] **Step 3: Run them and see them fail; implement; run the gate and the SDK gate.**
- [ ] **Step 4: In `deploy/sdk_e2e.py`**, register the first app with the three parts and expect
  `definition.matches()` true, then false after an endpoint is added in code only.
- [ ] **Step 5: Run the stack gates. Commit** `feat: endpoints, accepts and publishes in the definition`

CI: nothing new.

### Task 7: Callback tokens

**Files:**
- Modify: `deploy/keycloak/doorman-realm.json`, `compose.yaml` (`DOORMAN_CALLBACKS_SECRET` passed to `keycloak`),
  `.env.example`, `app/modules/apps/application/ports/identity.py`,
  `app/modules/apps/adapters/keycloak_identity.py`,
  `app/modules/apps/application/services/registration_service.py`, `tests/fakes/apps.py`,
  `clients/python/src/doorman_client/keys.py`, `client.py`, `__init__.py`, `deploy/e2e.py`,
  `docs/guide/operators.md` (the new `.env` value)
- Create: `clients/python/src/doorman_client/deliveries.py`, `clients/python/tests/test_deliveries.py`
- Test: `tests/modules/apps/adapters/test_keycloak_identity.py`, `tests/modules/apps/application/test_register.py`

**Interfaces:**
- Produces:
  ```python
  # Identity port
  def add_callback_scope(self, name: str) -> None      # the optional client scope "callback-<name>" on doorman-callbacks
  def remove_callback_scope(self, name: str) -> None   # missing: nothing

  # SDK
  @dataclass(frozen=True)
  class Delivery: id: str; kind: str; sender: str; name: str; payload: object = field(repr=False); attempt: int
  class Deliveries:
      async def verify(self, headers: Mapping[str, str], body: bytes | str) -> Delivery
  # Keys
  async def callback(self, token: str) -> None          # Unauthenticated unless the six checks pass
  ```
  `doorman.deliveries` is a `Deliveries`; Task 11 adds its other methods.
- Realm client: `clientId` `doorman-callbacks`, confidential, `serviceAccountsEnabled` true, `standardFlowEnabled`
  and direct grants false, `fullScopeAllowed` false, `defaultClientScopes` `["basic"]`, `optionalClientScopes` `[]`,
  attribute `access.token.lifespan` `"300"`, `secret` `${DOORMAN_CALLBACKS_SECRET}`.

- [ ] **Step 1: Write the failing adapter and use-case tests**:
  - `test_a_callback_scope_carries_only_the_app_as_audience`: `add_callback_scope("billing")` posts a client scope
    named `callback-billing` with one `oidc-audience-mapper` whose `included.client.audience` is `billing`, then puts
    it among the optional scopes of the client found by `clientId=doorman-callbacks`.
  - `test_removing_a_scope_that_is_not_there_does_nothing`.
  - `test_register` rows: "a registration makes the app's callback scope"; "a registration that fails after the
    scope was made removes it" (`FakeIdentity.scopes` is empty again, INV-06); "the scope cannot be made" is
    `Unreachable` with no app and the token unused.
- [ ] **Step 2: Write the failing SDK tests** (`a_token` from `conftest.py`, with
  `aud="billing", azp="doorman-callbacks"` as the good one):
  - `test_a_delivery_from_doorman_is_read`: the fields of the body, `payload` as sent.
  - `test_a_token_that_fails_any_of_the_six_checks_is_refused`, one row each: signed with `OTHER_KEY`; another
    issuer; expired; `aud=["billing", "doorman-api"]`; `aud="reports"`; `azp="billing"`; `typ="ID"`.
  - `test_headers_as_frameworks_give_them` (Review Focus): `{"authorization": "bearer <t>"}`,
    `{"AUTHORIZATION": "Bearer <t>"}` and an `httpx.Headers` pass; no header, `"Basic x"`, an empty token are
    `Unauthenticated`; the body as `bytes` and as `str` both read; a body that is not a JSON object of the six
    fields is `Unauthenticated`.
  - `test_no_token_or_payload_shows_in_the_error_or_the_repr`.
- [ ] **Step 3: Run them and see them fail; implement.** `_create` calls `add_callback_scope(definition.name)`
  inside its `try`, and `_undo` calls `remove_callback_scope` first. `callback` decodes as `verify` does, then
  requires `aud` to be exactly the app (the text, or a list of that one text), `azp == "doorman-callbacks"` and
  `typ == "Bearer"`.
- [ ] **Step 4: Add the client to the realm file and the secret to Compose and `.env.example`.** Add the value to
  the local `.env` without reading it, then make the realm again (this deletes local data, as the spec allows):

  ```bash
  grep -q '^DOORMAN_CALLBACKS_SECRET=' .env || printf 'DOORMAN_CALLBACKS_SECRET=%s\n' "$(openssl rand -hex 24)" >> .env
  docker compose down -v && docker compose up -d --build
  ```
- [ ] **Step 5: Add the live proof to `deploy/e2e.py`** (`callback_tokens(app, other)`; the script asks Keycloak as
  `doorman-callbacks` with `ENV["DOORMAN_CALLBACKS_SECRET"]` and `scope=callback-<app>`):
  - the token's `aud` is exactly the app, `azp` is `doorman-callbacks`, it lasts 300 seconds, and
    `app.client().deliveries.verify(...)` reads a delivery with it;
  - the same token is refused by the other app's `verify`, and by doorman (`GET /apps/self` is 401);
  - the app's own client-credentials token, and one it asks for with `scope=callback-<app>` (refused by Keycloak, or
    issued without that audience), are both refused by `verify`;
  - a token altered in its last character is refused;
  - a registration that fails leaves no `callback-<name>` scope in Keycloak (asked with the admin headers).
- [ ] **Step 6: Run every gate (doorman, SDK, stack, docs). Commit** `feat: callback tokens`

CI: no workflow change, but it depends on this task adding `DOORMAN_CALLBACKS_SECRET` to `.env.example`: the live
job fills its `.env` from the names there.

---

## Part 3: Jobs

### Task 8: Sending, reading and cancelling jobs, over fakes

**Files:**
- Create: `app/modules/relay/` (`domain/values.py`, `domain/delivery.py`, `domain/peer.py`, `domain/address.py`,
  `domain/errors.py`, `application/ports/peers.py`, `ports/queue.py`, `ports/outcomes.py`,
  `application/services/sending_service.py`, `application/controller.py`, `contract/__init__.py`,
  `contract/commands.py`, `contract/results.py`, `contract/views.py`)
- Create: `tests/fakes/relay.py`, `tests/modules/relay/builders.py`, `tests/modules/relay/application/helpers.py`
- Test: `tests/modules/relay/domain/test_delivery.py`, `test_peer.py`, `test_address.py`;
  `tests/modules/relay/application/test_send_jobs.py`, `test_read_deliveries.py`, `test_list_deliveries.py`,
  `test_cancel_deliveries.py`

**Interfaces:**
- Produces:
  ```python
  # domain/values.py
  DeliveryId = NewType("DeliveryId", str); PublicationId = NewType("PublicationId", str)

  # domain/delivery.py
  PENDING, DELIVERING, DELIVERED, FAILED, EXPIRED, CANCELLED = "pending", "delivering", "delivered", "failed", "expired", "cancelled"
  JOB, EVENT = "job", "event"
  MOST_ATTEMPTS, RETRY_WAITS, LEASE = 6, (10, 60, 300, 1800, 7200), 60
  LONGEST_WAIT, MOST_PAYLOAD, LONGEST_KEY, MOST_TARGETS = 604_800, 64 * 1024, 100, 100
  MOST_FROM_ONE, MOST_WAITING, MOST_IN_FLIGHT, MOST_A_PAGE = 1000, 10_000, 4, 100
  def after_failure(attempts: int, now: int) -> tuple[str, int | None]   # (PENDING, now + wait) or (FAILED, None)
  def check_send(name: str, payload: str, max_wait: int | None, key: str | None) -> int   # the seconds it may wait
  @dataclass(frozen=True)
  class Waiting: id: DeliveryId; kind: str; sender: str; receiver: str; name: str; payload: str = field(repr=False); expires_at: int
  @dataclass(frozen=True)
  class Record: id: DeliveryId; kind: str; sender: str; receiver: str; name: str; status: str; attempts: int; http_status: int | None; publication: PublicationId | None

  # domain/peer.py
  class Peer:
      def __init__(self, name: str, disabled: bool, cut_off: int | None, endpoints: Mapping[str, tuple[str, str | None]],
                   accepts: Mapping[str, tuple[str, tuple[str, ...]]], publishes: Mapping[str, tuple[str, ...]])
      def require_current(self, issued_at: int) -> None    # raises SenderRefused
      def takes(self, job: str, sender: str) -> str | None  # the endpoint's name; an app always takes its own
      def lets_hear(self, event: str, subscriber: str) -> bool
      def address(self, endpoint: str) -> tuple[str, str | None] | None   # (url, pace)

  # domain/address.py
  def reachable(ip: str) -> bool      # False for loopback, private, link-local, unspecified, multicast, reserved, or an address that does not parse

  # domain/errors.py
  SendInvalid, PayloadTooLarge, NoSuchTarget, SenderRefused, QueueFull, CreditsShort(retry_after: int | None)

  # ports
  class Peers(Protocol):
      def get(self, name: str) -> Peer | None
  @dataclass(frozen=True)
  class Accepted: ids: Mapping[str, DeliveryId]; charged: Mapping[str, int]      # ids by receiver
  class Queue(Protocol):
      def accept(self, jobs: tuple[Waiting, ...], key: str | None, spend: Mapping[str, int], now: int) -> Accepted
      def get(self, sender: str, ids: tuple[str, ...]) -> tuple[Record, ...]
      def page(self, sender: str, status: str | None, publication: str | None, after: str | None) -> tuple[Record, ...]
      def cancel(self, sender: str, ids: tuple[str, ...], now: int) -> tuple[Record, ...]
  class Outcomes(Protocol):
      def record(self, delivery: Record) -> None       # fire-only: one line per final status
  ```
  `accept` writes the take and the rows in one transaction, returns the first answer for a `(sender, key)` seen in
  the last 24 hours, and raises `QueueFull` past a cap and `CreditsShort` for a short balance (Task 15 gives it
  balances; until then `spend` is passed and `charged` is empty). `cancel` changes only the sender's own `pending`
  rows and returns those it changed. `page` returns up to `MOST_A_PAGE + 1` in ID order.

  Commands: `SendJobs(app, to: tuple[str, ...], name, payload: str, max_wait: int | None = None,
  spend: Mapping[str, int] = {}, key: str | None = None, issued_at: int = 0)`, `ReadDeliveries(app, ids)`,
  `ListDeliveries(app, status=None, publication=None, after=None)`, `CancelDeliveries(app, ids)`.
  `payload` is the JSON text.

  Results:
  ```python
  SendJobsResult         = Sent | Unknown | Short | Full | TooLarge | Rejected | Refused | Unreachable   # Sent(ids, charged); Short(retry_after)
  ReadDeliveriesResult   = DeliveriesRead | Unknown | Rejected | Unreachable                              # DeliveriesRead(deliveries: tuple[DeliveryView, ...])
  ListDeliveriesResult   = DeliveriesListed | Rejected | Unreachable                                      # DeliveriesListed(deliveries, next)
  CancelDeliveriesResult = Cancelled | Rejected | Unreachable                                             # Cancelled(ids)
  # views.py
  @dataclass(frozen=True)
  class DeliveryView: id: DeliveryId; kind: str; to: str; name: str; status: str; attempts: int; http_status: int | None; publication: PublicationId | None
  ```
  `RelayController(sending: SendingService)` has `send`, `read`, `list`, `cancel`; later tasks add services and
  methods to it.

- [ ] **Step 1: Write the fakes**: `FakePeers(peers)`; `FakeQueue` holding rows in a dict, doing what the port says
  (caps as attributes so a test can lower them), with `down=True` raising `Unavailable`.
- [ ] **Step 2: Write the failing domain tests**: `after_failure(n, 1000)` for n = 1..6 gives
  `(PENDING, 1010)`, `1060`, `1300`, `2800`, `8200`, then `(FAILED, None)`; `check_send` returns 604,800 when
  `max_wait` is left out and refuses 0, 604,801, a key of 101 characters and a name off the pattern; a payload of
  65,536 bytes passes and 65,537 raises `PayloadTooLarge`; **(Review Focus)** a payload of 30,000 `"é"` in a JSON
  string is measured as its UTF-8 bytes (60,002) and passes, and 33,000 of them does not; `Peer.takes`: own job with
  no `from_apps` is the endpoint, another sender not listed is `None`, listed is the endpoint, an undeclared job is
  `None`; `reachable`: `127.0.0.1`, `10.1.2.3`, `172.16.0.1`, `192.168.1.1`, `169.254.169.254`, `::1`, `fe80::1`,
  `fc00::1`, `0.0.0.0`, `not-an-ip` are false, `93.184.216.34` and `2606:2800:220:1::1` true.
- [ ] **Step 3: Write the failing use-case tables.** `test_send_jobs` rows:
  - "an app sends itself a job": `Sent({"shop": <id>}, {})`, and a `ReadDeliveries` shows it `pending`, attempts 0;
  - "one payload to several apps makes one job each"; "a target named twice gets one job";
  - "no such app", "the app does not take that name", "the app does not take it from this sender": each `Unknown()`,
    equal;
  - "one bad target refuses the whole list": `Unknown()` and nothing queued;
  - "a disabled receiver's job is accepted and waits";
  - "a payload over 64 KiB": `TooLarge()`; "`max_wait` of 0", "101 targets", "no target": `Rejected`;
  - "1,000 already waiting from this sender" and "10,000 waiting for the receiver": `Full()`;
  - "a sender disabled since its token was checked" and "a token from the second of the cut-off": `Refused()`;
  - "the same key again": the first `Sent`, and one job in the queue;
  - "the database is down": `Unreachable()`.

  `test_read_deliveries`: own delivery read; another sender's ID and an unknown ID are both `Unknown()`; 101 IDs
  `Rejected`; unreachable. `test_list_deliveries`: only what the app sent; `status="failed"` filters; a status that
  is not one of the six is `Rejected`; 101 rows give 100 and `next`; unreachable. `test_cancel_deliveries`: a pending
  one is cancelled and recorded once with `Outcomes` (`Mock(spec=Outcomes)`); one that is `delivering`, final,
  unknown or another sender's is not in `Cancelled.ids`; 101 IDs `Rejected`; unreachable.
- [ ] **Step 4: Run them and see them fail; implement.** The service checks the call, reads every target with
  `Peers`, reads the sender again and calls `require_current(issued_at)` just before `Queue.accept`, and makes IDs
  with `uuid.uuid4().hex`.
- [ ] **Step 5: Run the gate. Commit** `feat: the relay module sends, reads and cancels jobs`

CI: nothing new.

### Task 9: Claiming, delivering and sweeping, over fakes

**Files:**
- Create: `app/modules/relay/application/ports/callback_tokens.py`, `ports/callbacks.py`,
  `application/services/dispatch_service.py`
- Modify: `app/modules/relay/application/ports/queue.py`, `application/controller.py`, `contract/`,
  `tests/fakes/relay.py`, `tests/modules/relay/application/helpers.py`
- Test: `tests/modules/relay/application/test_claim_deliveries.py`, `test_deliver_attempt.py`, `test_sweep_queue.py`

**Interfaces:**
- Consumes: everything of Task 8.
- Produces:
  ```python
  class CallbackTokens(Protocol):
      def token_for(self, receiver: str) -> str | None        # None when Keycloak gives none
  class Callbacks(Protocol):
      def post(self, url: str, token: str, body: bytes) -> int | None    # the status, or None when nothing came back in time or the address is refused

  # added to Queue
  def due(self, now: int, limit: int) -> tuple[str, ...]
  def claiming(self, receiver: str, now: int) -> AbstractContextManager[Claiming | None]
  def finish(self, id: str, attempts: int, status: str, http_status: int | None, due_at: int | None, now: int) -> Record | None
  def sweeping(self) -> AbstractContextManager[bool]
  def expire(self, now: int) -> tuple[Record, ...]
  def routes(self) -> tuple[tuple[str, str, str, str], ...]              # (kind, sender, receiver, name) of what is pending
  def cancel_route(self, kind: str, sender: str, receiver: str, name: str, now: int) -> tuple[Record, ...]
  def forget(self, now: int) -> None
  class Claiming(Protocol):
      def put_back(self) -> tuple[Record, ...]            # expired leases: pending again, or failed after the sixth; returns those that failed
      def in_flight(self) -> int
      def candidates(self, limit: int) -> tuple[Waiting, ...]
      def cancel(self, ids: tuple[str, ...]) -> tuple[Record, ...]
      def paced(self, balance: str) -> int | None         # takes 1; None when taken or when there is no such balance, else seconds to wait
      def wait(self, id: str, until: int) -> None
      def take(self, ids: tuple[str, ...]) -> Mapping[str, int]    # marks delivering, attempts + 1, lease now + 60; attempts by ID

  # contract
  @dataclass(frozen=True)
  class Attempt: id: DeliveryId; receiver: str; number: int; url: str = field(repr=False); token: str = field(repr=False); body: str = field(repr=False)
  ClaimDeliveries(room: int); DeliverAttempt(attempt: Attempt); SweepQueue()
  ClaimDeliveriesResult = Claimed | Unreachable                              # Claimed(attempts: tuple[Attempt, ...])
  DeliverAttemptResult  = Delivered | Retrying | Failed | Lost | Unreachable
  SweepQueueResult      = Swept | Busy | Unreachable                         # Swept(expired: int, cancelled: int)
  ```
  `due` lists receivers, oldest first, that have a `pending` row whose retry time has passed **or a `delivering` row
  whose lease has run out** (Design gaps, 1), skipping disabled receivers. `claiming` yields `None` when another
  dispatcher holds `claim:<receiver>`. `finish` writes only `WHERE status = 'delivering' AND attempts = <attempts>`
  and returns `None` when that matched nothing. `sweeping` yields whether this process got the `sweep` lock.
  `RelayController` gains `claim`, `deliver`, `sweep` and takes a `DispatchService`.

- [ ] **Step 1: Extend `FakeQueue`** with these (leases and locks as plain attributes), and add
  `FakeCallbackTokens(tokens=None, none_for=())`, `FakeCallbacks(answers)` (a status per URL, `None` for no answer).
- [ ] **Step 2: Write the failing tables.**

  `test_claim_deliveries`:
  - "a due delivery is claimed": `Claimed((Attempt(id, "shop", 1, url, token, body),))`, and the body decodes to
    `{"id", "kind": "job", "sender", "name", "payload", "attempt": 1}` with the payload as sent;
  - "at most 4 in flight to one receiver": 6 due, 4 claimed; with 3 already `delivering`, 1 claimed;
  - "room is not exceeded": `ClaimDeliveries(2)` with two receivers of 4 due each claims 2;
  - "a receiver with no token is skipped and no attempt is counted";
  - "a receiver another dispatcher is claiming for is skipped";
  - "a disabled receiver is skipped"; "a retry not yet due is left";
  - "a job whose sender is disabled is cancelled, not delivered" (recorded with `Outcomes`);
  - "a job the receiver no longer accepts from the sender is cancelled";
  - "a job whose endpoint is gone is cancelled";
  - "an expired lease is put back and counted as an attempt" (attempts stay, status `pending`, then claimed as
    attempt 2 in the same round);
  - "a receiver with only an expired lease is still visited";
  - "an expired lease on the sixth attempt fails" (recorded);
  - "the database is down": `Unreachable()`.

  `test_deliver_attempt`: 204 → `Delivered()`, status `delivered`, `http_status` 204, recorded once; 500 →
  `Retrying()`, `pending`, retry at now + 10, `http_status` 500; 301 → `Retrying()`; no answer → `Retrying()` with
  `http_status` `None`; the sixth failure → `Failed()`, recorded; a result after the lease was lost (the row was
  claimed again, attempts differ) → `Lost()` and the row is untouched; database down → `Unreachable()`.

  `test_sweep_queue`: a pending delivery past `expires_at` is expired, one waiting for a retry too, a `delivering`
  one never; pending jobs of a disabled sender, of a withdrawn `from_apps` entry and of a removed job name are
  cancelled; each is recorded; `Swept(expired, cancelled)` counts them; another process holds the lock → `Busy()`
  and nothing changes; running it twice changes nothing more; database down → `Unreachable()`.
- [ ] **Step 3: Run them and see them fail; implement `DispatchService`.** `claim`: for each receiver of
  `due(now, room)`, stop when room is used; get the token; enter `claiming`; `put_back`; take
  `candidates(MOST_IN_FLIGHT - in_flight())` (and no more than the room left); cancel those the sender's or the
  receiver's `Peer` no longer allows; `take` the rest and build each `Attempt`. `deliver`: `Callbacks.post`, then
  `finish` with `DELIVERED` for a 2xx, else `after_failure`. `sweep`: under `sweeping`, `expire`, then for each of
  `routes()` that the two `Peer`s no longer allow, `cancel_route`, then `forget`.
- [ ] **Step 4: Run the gate. Commit** `feat: the relay module claims, delivers and sweeps`

CI: nothing new.

### Task 10: The queue in the database, and the callback client

**Files:**
- Create: `app/platform/sql/tables/relay.py`, `app/platform/callbacks.py`,
  `app/modules/relay/adapters/db_queue.py`, `db_peers.py`, `keycloak_callback_tokens.py`, `http_callbacks.py`,
  `loki_outcomes.py`
- Modify: `app/bootstrap/migrations/m0001_initial.py`
- Test: `tests/modules/relay/adapters/test_db_queue.py`, `test_db_peers.py`, `test_keycloak_callback_tokens.py`,
  `test_http_callbacks.py`, `test_loki_outcomes.py`

**Interfaces:**
- Consumes: the ports of Tasks 8 and 9; `transaction`, `try_xact_lock`, `holding`, `forget_keys` (Task 3); `Loki`.
- Produces:
  ```python
  # tables/relay.py
  class DeliveryRow:      # "deliveries": id (pk), kind, sender, receiver, name, publication_id?, payload: Text?, status, attempts,
                          # http_status?, accepted_at, expires_at, due_at, lease_until?, finished_at?, key?, spent: JSON?, refunded: bool
                          # indexes: (status, due_at), (status, lease_until), (receiver, status), (sender, id), (publication_id); unique (sender, key, receiver)
  class PublicationRow:   # "publications": id (pk), publisher, event, key?, copies, spent: JSON?, refunded: bool, accepted_at; unique (publisher, key)
  class SubscriptionRow:  # "subscriptions": subscriber (pk), publisher (pk), event (pk), endpoint; index (publisher, event)

  # platform/callbacks.py
  class CallbackTokenClient:
      def __init__(self, http: httpx.Client, base_url: str, realm: str, secret: str | None)
      def token(self, app: str) -> str | None       # client_credentials, scope=callback-<app>; kept until 60 s before it ends; None with no secret or no answer
  class Webhooks:
      def __init__(self, http: httpx.Client, allow_local: bool)
      def resolve(self, host: str, port: int) -> tuple[str, ...]
      def post(self, url: str, address: str | None, token: str, body: bytes) -> int | None
  ```
  `Webhooks.post` sends to `address` when one is given (the URL's host replaced by it, the `Host` header and the TLS
  server name kept as the URL's host through the request's `sni_hostname` extension), with
  `httpx.Timeout(10.0, connect=3.0)`, no redirect followed, the answer's body not read; any `httpx.HTTPError` is
  `None`. Neither class logs a URL's query, a token or a body.
  `DbQueue(engine)`, `DbPeers(engine)`, `KeycloakCallbackTokens(client)`, `HttpCallbacks(webhooks)`,
  `LokiOutcomes(loki)`.

- [ ] **Step 1: Write the failing adapter tests.**

  `test_db_queue.py` (SQLite): every port method of Tasks 8 and 9 against rows, in particular
  - `test_accept_writes_one_row_for_each_target_and_returns_them_by_receiver`;
  - `test_the_same_key_within_a_day_returns_the_first_rows` and `test_a_key_older_than_a_day_is_new`;
  - `test_a_key_two_requests_send_at_once_makes_one_set_of_jobs` (Review Focus): the unique index refuses the
    second insert; the adapter rolls back and returns the first rows, and nothing raises;
  - `test_the_caps_count_only_what_is_waiting`: 1,000 pending from one sender raises `QueueFull`, final rows do not
    count;
  - `test_a_cancel_and_a_claim_cannot_both_win`: after `take`, `cancel` returns nothing; after `cancel`, `take`
    returns nothing for that ID;
  - `test_finish_changes_nothing_once_the_attempt_number_moved_on`;
  - `test_put_back_fails_the_sixth_attempt`;
  - `test_due_lists_oldest_first_and_skips_disabled_receivers`;
  - `test_forget_removes_payloads_after_3_days_records_after_30_and_keys_after_one` (also `credit_keys`);
  - `test_a_payload_is_stored_and_read_back_byte_for_byte` (Review Focus): `{"name": "ação ✓"}` as text.

  `test_db_peers.py`: an `apps` row with the three parts becomes a `Peer` whose `takes`, `lets_hear` and `address`
  answer from them; a row without them (no endpoints) takes nothing; no row is `None`.

  `test_keycloak_callback_tokens.py` and `test_http_callbacks.py` (stub clients):
  - no token from the client is `None`;
  - `test_a_host_that_resolves_to_an_inner_address_is_not_called`: the stub resolves `shop.example` to `10.0.0.5`;
    `post` returns `None` and the stub's `post` was not called;
  - `test_one_inner_address_among_several_refuses_the_call`;
  - `test_the_call_goes_to_the_address_that_was_checked`: resolves to `93.184.216.34`; the stub's `post` got that
    address with the URL unchanged;
  - `test_plain_http_is_refused_unless_local_callbacks_are_allowed`, and with them allowed nothing is resolved or
    checked;
  - `test_a_host_that_does_not_resolve_is_a_failed_attempt`.

  `test_loki_outcomes.py`: one final `Record` pushes one line to `{"app": sender}` and one to `{"app": receiver}`
  (one line when they are the same app), a JSON object of `id`, `kind`, `name`, `sender`, `receiver`, `status`,
  `attempts`, `http_status`; `Unavailable` and `LokiRefused` from Loki are swallowed.
- [ ] **Step 2: Run them and see them fail; implement.** In `DbQueue`: every transition is one `UPDATE … WHERE
  status = …` with `RETURNING`; `claiming` opens a `transaction`, returns `None` unless
  `try_xact_lock(session, f"claim:{receiver}")`, and selects candidates
  `with_for_update(skip_locked=True)`; `sweeping` is `holding(engine, "sweep")`. `HttpCallbacks.post` parses the URL,
  and unless local callbacks are allowed requires `https`, resolves, and refuses unless every address is
  `reachable`.
- [ ] **Step 3: Add the three tables to `TABLES`; run the gate. Commit** `feat: the queue in Postgres and the callback client`

CI: nothing new.

### Task 11: The job routes and the SDK

**Files:**
- Create: `app/web/routes/relay.py`, `clients/python/src/doorman_client/jobs.py`,
  `clients/python/tests/test_jobs.py`
- Modify: `app/web/dependencies.py` (`relay_controller`, `sending_app` with kind `"send-"`), `app/bootstrap/wiring.py`
  (`build` returns the `RelayController` as a fifth value; `Settings.loki_url` feeds `LokiOutcomes`),
  `app/bootstrap/app.py`, `tests/web/conftest.py`, `tests/web/routes/test_sdk_coverage.py`,
  `clients/python/src/doorman_client/routes.py`, `deliveries.py`, `client.py`, `__init__.py`,
  `clients/python/tests/test_calls.py`, `test_deliveries.py`
- Test: `tests/web/routes/test_relay.py`

**Interfaces:**
- Consumes: `RelayController` and its contract (Tasks 8, 9); the adapters (Task 10).
- Produces:

  | Route | Body | Answer |
  |---|---|---|
  | `POST /jobs` | `{"to": name or [names], "name", "payload", "max_wait"?, "spend"?: {balance: n}, "key"?}` | 200 `{"ids": {app: id}, "charged": {balance: n}}` |
  | `GET /deliveries/{id}` | | 200 a delivery |
  | `POST /deliveries/read` | `{"ids": [..]}` | 200 `{"deliveries": [..]}` |
  | `GET /deliveries?status=&publication=&after=` | | 200 `{"deliveries": [..], "next": id or null}` |
  | `POST /deliveries/cancel` | `{"ids": [..]}` | 200 `{"cancelled": [ids]}` |

  A delivery is `{"id", "kind", "to", "name", "status", "attempts", "http_status", "publication"}`. `Unknown` 404
  "No such app, or it does not accept this from you." (one wording); `Short` 402 with `Retry-After` when known;
  `Full` 429; `TooLarge` 413; `Rejected` 422; `Refused` 401; `Unreachable` 503. `POST /jobs` is admitted by
  `sending_app` and counts each target with `per_entry(..., "send-", targets, PER_APP, PER_ADDRESS)`; the others by
  `calling_app`. The payload is passed on as `json.dumps(payload, ensure_ascii=False, separators=(",", ":"))`.

  ```python
  # SDK
  @dataclass(frozen=True) class Sent: id: str | list[str]; charged: dict[str, int]
  @dataclass(frozen=True) class DeliveryStatus: id: str; kind: str; to: str; name: str; status: str; attempts: int; http_status: int | None; publication: str | None
  Spend = str | tuple[str, int] | Mapping[str, int] | Iterable[str | tuple[str, int]]
  class Jobs:
      async def send(self, to: str | Iterable[str], name: str, payload: object = None, *, max_wait: int | None = None, spend: Spend | None = None, key: str | None = None) -> Sent
  class Deliveries:      # besides verify
      async def get(self, id: str | Iterable[str]) -> DeliveryStatus | list[DeliveryStatus]
      def list(self, *, status: str | None = None, publication: str | None = None) -> AsyncIterator[DeliveryStatus]
      async def cancel(self, id: str | Iterable[str]) -> list[str]
  ```
  `spend="labels:acme"` is `{"labels:acme": 1}`; `("events:acme", 5)` is `{"events:acme": 5}`. `list` walks every
  page, as `Items.visible_to` does. `Sent.id` is one ID for one target and a list, in the order given, for several.
  `ROUTES` gains the five routes: `Jobs.send`, `Deliveries.get` (both read routes), `Deliveries.list`,
  `Deliveries.cancel`.

- [ ] **Step 1: Write the failing rendering tests**: a `(result, shown)` table per route;
  `test_every_refusal_of_a_target_reads_the_same`; `test_sends_are_counted_apart_and_once_for_each_target`
  (keys `send-app:billing`, `send-ip:…`); `test_the_sender_is_the_app_the_token_names` (a body field `sender` is
  unknown, and the command carries `caller.app` and `caller.issued_at`);
  `test_a_payload_keeps_its_letters` (Review Focus): `{"payload": "ação ✓"}` reaches the command as
  `'"ação ✓"'`, not escaped; `test_a_missing_payload_is_null`.
- [ ] **Step 2: Write the failing SDK tests**: `APP_CALLS` rows for the five routes with exact bodies; the three
  forms of `spend`; `test_one_target_answers_one_id_and_a_list_answers_each`; `test_list_walks_every_page`;
  `test_a_402_carries_retry_after`.
- [ ] **Step 3: Run them and see them fail; implement; run the gate and the SDK gate.**
- [ ] **Step 4: Commit** `feat: the job and delivery routes, and the SDK`

CI: nothing new.

### Task 12: The dispatcher

**Files:**
- Create: `app/worker/__init__.py`, `app/worker/dispatcher.py`, `app/bootstrap/dispatcher.py`
- Modify: `architecture/doorman/doorman.yaml` (the `worker/` part, exactly as below), `app/bootstrap/settings.py`
  (`DispatcherSettings`), `app/bootstrap/wiring.py` (`build_relay`), `compose.yaml` (the `dispatcher` service;
  `ALLOW_LOCAL_CALLBACKS`), `deploy/e2e.py`, `deploy/sdk_e2e.py`
- Test: `tests/worker/test_dispatcher.py`

**Interfaces:**
- Consumes: `RelayController.claim`, `.deliver`, `.sweep` and their contract (Task 9).
- Produces:
  ```python
  class Dispatcher:
      def __init__(self, relay: RelayController, threads: int = 20, pause: float = 1.0, sweep_every: float = 30.0)
      def round(self) -> int                       # claims for the free threads, hands each attempt to one; how many it claimed
      def run(self, stop: threading.Event) -> None  # a round; a pause only after a round that claimed nothing; a sweep every 30 seconds
  @dataclass(frozen=True)
  class DispatcherSettings: database_url; keycloak_url; keycloak_realm; callbacks_secret; loki_url; allow_local_callbacks
  def build_relay(engine, clock, http, tokens: CallbackTokenClient, webhooks: Webhooks, loki: Loki) -> RelayController
  ```
  `python -m app.bootstrap.dispatcher` reads `DispatcherSettings.from_env` (`DATABASE_URL`, `KEYCLOAK_URL`,
  `KEYCLOAK_REALM`, `KEYCLOAK_CALLBACKS_SECRET`, `LOKI_URL`, `ALLOW_LOCAL_CALLBACKS`), logs as `main.py` does, stops
  on `SIGTERM`, and creates no table. The API builds its relay with `CallbackTokenClient(..., secret=None)`.

  The profile part, inserted before `bootstrap/` and changed nowhere else:

  ```yaml
    worker/:
      role: "the only place for loops that run without a request; each calls module controllers"
      litmus: >-
        Does it run on a timer or a thread instead of a request, and only ask a controller that was built elsewhere to
        do the work, deciding nothing itself? If yes, it goes here. If it builds anything or starts the program, it
        belongs in `bootstrap/`. If it decides what is due, valid or allowed, it belongs in the module. If it serves a
        request, it belongs in `web/`.
      imports:
        may: [parts.controller, parts.contract, parts.kernel, parts.kernel-logic]
      uses:
        never: environment
      tests: rendering
  ```

  The Compose service: the same image, `command: ["/srv/.venv/bin/python", "-m", "app.bootstrap.dispatcher"]`, no
  published port, `deploy: {replicas: 2}`, `depends_on` `doorman` and `keycloak` healthy, `restart: unless-stopped`,
  and only the six variables above (`KEYCLOAK_CALLBACKS_SECRET: ${DOORMAN_CALLBACKS_SECRET:?set it in .env}`,
  `ALLOW_LOCAL_CALLBACKS: "true"`). The `doorman` service does not get the callbacks secret.

- [ ] **Step 1: Add the part; run `uv run xarch profile check` and `uv run xarch where app/worker/dispatcher.py`.**
  Expected: the profile is valid and the path lies in `worker/`, tested by the rendering tier. If the check asks for
  any other profile change, stop and report it.
- [ ] **Step 2: Write the failing tests** (a fake controller: a `Mock` whose `claim`, `deliver`, `sweep` return
  contract values):
  - `test_a_round_hands_every_claimed_attempt_to_a_thread`: `claim` returns 3 attempts; after the pool drains,
    `deliver` was called once with each and `round()` returned 3;
  - `test_a_round_asks_only_for_the_threads_that_are_free`: with `threads=2` and two deliveries blocked on an event,
    the next `claim` is `ClaimDeliveries(0)` or not made at all;
  - `test_an_idle_round_is_followed_by_a_pause_and_a_busy_one_is_not` (the pause is injected and recorded);
  - `test_the_sweep_runs_every_30_seconds` (time injected);
  - `test_an_unreachable_database_does_not_stop_the_loop`: `claim` returns `Unreachable()`; `run` goes on until
    `stop` is set;
  - `test_a_failure_inside_one_delivery_does_not_stop_the_others`.
- [ ] **Step 3: Run them and see them fail; implement the loop, the settings, `build_relay`, the entry point and the
  Compose service; run the gate.**
- [ ] **Step 4: Add the live proof to `deploy/e2e.py`** (`jobs_are_delivered(app, other)`). A receiver is started
  inside the `doorman` container with the standard library (`docker compose exec -T doorman … -c RECEIVER`), on port
  9200: `/ok` answers 204, `/slow` after 2 seconds, `/hang` after 30, `/fail` 500; it records each request's time,
  `Authorization`, body and how many were open at once, and `/report` returns the records (read through a second
  `exec`). The app's endpoints point at `http://doorman:9200/…`. Then:
  - an app sends itself a job: its status becomes `delivered` with 1 attempt and `http_status` 204; the recorded
    headers and body pass `doorman.deliveries.verify`, and the payload (`{"text": "ação ✓"}`) is equal;
  - `docker compose ps dispatcher` shows 2 running; 40 jobs to `/slow`: every ID was received exactly once and never
    more than 4 were open at once;
  - a job to `/fail` has 1 attempt and is `pending` after the first try; `cancel` returns its ID, a second `cancel`
    returns nothing, and it is not tried again;
  - a job to `/fail` with `max_wait=1` is `expired` within 45 seconds;
  - a job to `/hang`: once the receiver has it, `docker compose kill dispatcher` then
    `docker compose up -d dispatcher`; within 75 seconds the receiver has the same ID again with `"attempt": 2`;
  - a payload of 65,537 bytes is 413; a send to an app that does not exist, and one to `other` for a name it does not
    accept, give the same 404 and detail;
  - inside the container, `Webhooks(http, allow_local=False)` behind `HttpCallbacks` returns `None` for
    `https://localhost/x` and for a host resolving to `127.0.0.1`, and `DispatcherSettings.from_env` without
    `ALLOW_LOCAL_CALLBACKS` has it false.
- [ ] **Step 5: Add `jobs.send`, `deliveries.get`, `.list`, `.cancel` and `.verify` to `deploy/sdk_e2e.py`.**
- [ ] **Step 6: Run every gate. Commit** `feat: the dispatcher`

CI: `xarch check` now reads the `worker/` part (no workflow change). The live job starts two `dispatcher` containers
and waits for them (`--wait`), and `deploy/e2e.py` grows by about three minutes (the kill proof alone waits up to 75
seconds): check the job's time limit still fits, and that its runner may `docker compose kill` and `up` again.

---

## Part 4: Events

### Task 13: Subscriptions and publishing, in the module and the database

**Files:**
- Create: `app/modules/relay/application/ports/subscriptions.py`,
  `application/services/subscription_service.py`, `app/modules/relay/adapters/db_subscriptions.py`
- Modify: `app/modules/relay/domain/delivery.py` (`MOST_SUBSCRIPTIONS = 200`, `check_event`),
  `application/ports/queue.py`, `ports/outcomes.py`, `services/sending_service.py`, `services/dispatch_service.py`,
  `application/controller.py`, `contract/`, `adapters/db_queue.py`, `adapters/loki_outcomes.py`,
  `tests/fakes/relay.py`, `app/bootstrap/wiring.py`
- Test: `tests/modules/relay/application/test_subscribe.py`, `test_unsubscribe.py`, `test_list_subscriptions.py`,
  `test_publish_event.py`; rows added to `test_claim_deliveries.py` and `test_sweep_queue.py`;
  `tests/modules/relay/adapters/test_loki_outcomes.py`;
  `tests/modules/relay/adapters/test_db_subscriptions.py`, `test_db_queue.py`

**Interfaces:**
- Produces:
  ```python
  @dataclass(frozen=True) class Subscription: subscriber: str; publisher: str; event: str; endpoint: str   # domain/delivery.py
  class Subscriptions(Protocol):
      def put(self, subscriber: str, publisher: str, event: str, endpoint: str) -> None    # raises TooManySubscriptions past 200; again: moves the endpoint
      def remove(self, subscriber: str, publisher: str, event: str) -> None
      def of(self, subscriber: str) -> tuple[Subscription, ...]
      def to(self, publisher: str, event: str) -> tuple[Subscription, ...]
      def get(self, subscriber: str, publisher: str, event: str) -> Subscription | None
  # added to Queue
  def publish(self, publication: PublicationId, publisher: str, event: str, copies: tuple[Waiting, ...], key: str | None, spend: Mapping[str, int], now: int) -> Publication
  @dataclass(frozen=True) class Publication: id: PublicationId; copies: int; skipped: tuple[str, ...]; charged: Mapping[str, int]
  # added to Outcomes (fire-only)
  def skipped(self, publication: PublicationId, publisher: str, subscriber: str, event: str) -> None

  Subscribe(app, events: tuple[str, ...], endpoint, issued_at=0); Unsubscribe(app, events, issued_at=0); ListSubscriptions(app)
  PublishEvent(app, event, payload: str, max_wait=None, spend={}, key=None, issued_at=0)
  SubscribeResult         = Subscribed | Unknown | Rejected | Refused | Unreachable
  UnsubscribeResult       = Unsubscribed | Rejected | Refused | Unreachable
  ListSubscriptionsResult = SubscriptionsListed | Unreachable            # SubscriptionsListed(subscriptions: tuple[SubscriptionView, ...]); view: event "<publisher>.<event>", endpoint
  PublishEventResult      = Published | Rejected | Short | TooLarge | Refused | Unreachable   # Published(id, copies, skipped: int, charged)
  ```
  `Queue.publish`, in its one transaction, counts what waits for each subscriber and leaves out every copy whose
  receiver is over a waiting cap (1,000 from this publisher, 10,000 in all): `Publication.skipped` names those
  subscribers and `copies` counts the rows written. A publish is never refused for a full queue. With no copy
  written, nothing is taken from `spend` and `charged` is empty. A key seen again returns the first `Publication`,
  its skips included, and logs nothing more. The service calls `Outcomes.skipped` once for each skipped subscriber;
  `LokiOutcomes` writes one line to `{"app": publisher}` and one to `{"app": subscriber}`: a JSON object of
  `publication`, `event`, `publisher`, `subscriber` and `"status": "skipped"`, `"reason": "queue full"`, never the
  payload, and swallows Loki's failures as for a delivery.
  `RelayController` gains `subscribe`, `unsubscribe`, `subscriptions`, `publish` and takes a `SubscriptionService`.
  An event copy is a `Waiting` of kind `EVENT` whose `sender` is the publisher and `name` the event; its endpoint is
  read from the subscription at each attempt.

- [ ] **Step 1: Write the failing tables.**
  - `test_subscribe`: subscribed to an event that lists the app; again with the same endpoint changes nothing; again
    with another endpoint moves it; a list of events subscribes each or none; an event the publisher does not list
    the app for, an event the publisher does not declare and a publisher that does not exist are each `Unknown()`,
    equal; an endpoint the app did not declare, an event not written `<publisher>.<event>`, 101 events are
    `Rejected`; the 201st subscription is `Rejected` naming the 200; a disabled or cut-off caller is `Refused()`;
    unreachable.
  - `test_unsubscribe`: removed; one that was never there is `Unsubscribed()` too; rejected; refused; unreachable.
  - `test_list_subscriptions`: the app's own only; unreachable.
  - `test_publish_event`: one copy for each subscriber, `Published(id, 2, {})`; no subscriber: `Published(id, 0, {})`
    and nothing queued; an event the definition does not list is `Rejected` (422); a subscriber the publisher no
    longer lists gets no copy; a subscriber whose endpoint is gone gets no copy; a new subscriber gets nothing
    published before it subscribed; the same key again is the first answer; payload too large; a disabled publisher
    `Refused()`; unreachable. For a full queue (`Outcomes` is `Mock(spec=Outcomes)`):
    - "one subscriber's queue is full": of two subscribers, `Published(id, 1, 1, {})`; the other has its copy, the
      full one has no new row, and `skipped` was called once with the publication, the publisher, that subscriber
      and the event;
    - "full from this publisher alone" (1,000 waiting from it) and "full in all" (10,000 waiting) both skip;
    - "every subscriber's queue is full": `Published(id, 0, 2, {})`, nothing queued, `skipped` called twice;
    - "the same key again after a skip": the first answer, and `skipped` is not called again.
  - `test_loki_outcomes.py`: a skip pushes the line above to both apps' streams, and no field holds the payload.
  - Claim and sweep rows: "an event copy goes to the subscription's endpoint, with kind `event`, the publisher as
    sender"; "a copy whose subscription was removed is cancelled"; "a copy whose subscriber was taken off the
    publisher's list is cancelled"; the same two in the sweep.
  - Adapters: `put` twice keeps one row; the 201st raises; `publish` writes the publication and its copies in one
    transaction and a second publish with the key returns the first;
    `test_a_publish_leaves_out_only_the_subscribers_whose_queue_is_full` (final rows do not count toward a cap).
- [ ] **Step 2: Run them and see them fail; implement; run the gate.**
- [ ] **Step 3: Commit** `feat: subscriptions and publishing`

CI: nothing new.

### Task 14: The event routes, the SDK, and two apps

**Files:**
- Modify: `app/web/routes/relay.py`, `clients/python/src/doorman_client/jobs.py` (`Events`), `routes.py`,
  `client.py`, `__init__.py`, `clients/python/tests/test_calls.py`, `test_jobs.py`, `deploy/e2e.py`,
  `deploy/sdk_e2e.py`
- Test: `tests/web/routes/test_relay.py`

**Interfaces:**
- Produces:

  | Route | Body | Answer |
  |---|---|---|
  | `POST /events/{event}` | `{"payload", "max_wait"?, "spend"?, "key"?}` | 200 `{"id", "copies", "skipped", "charged"}` |
  | `PUT /subscriptions` | `{"events": [..], "endpoint"}` | 204 |
  | `POST /subscriptions/remove` | `{"events": [..]}` | 204 |
  | `GET /subscriptions` | | 200 `{"subscriptions": [{"event", "endpoint"}]}` |

  `POST /events/{event}` is admitted by `sending_app` and counts once.

  ```python
  @dataclass(frozen=True) class Published: id: str; copies: int; skipped: int; charged: dict[str, int]
  @dataclass(frozen=True) class Subscription: event: str; endpoint: str
  class Events:
      async def publish(self, event: str, payload: object = None, *, max_wait: int | None = None, spend: Spend | None = None, key: str | None = None) -> Published
      async def subscribe(self, event: str | Iterable[str], *, endpoint: str) -> None
      async def unsubscribe(self, event: str | Iterable[str]) -> None
      async def subscriptions(self) -> list[Subscription]
  ```
  `ROUTES` gains `Events.publish`, `Events.subscribe`, `Events.unsubscribe`, `Events.subscriptions`.

- [ ] **Step 1: Write the failing rendering and SDK tests**: a `(result, shown)` table per route; the publisher is
  told the number of copies and of skipped subscribers and nothing about who (`Published(id, 1, 1, {})` shows
  `{"id", "copies": 1, "skipped": 1, "charged": {}}`, status 200); `APP_CALLS` rows with exact bodies; one event is sent as a list of
  one; an event name is one path segment (`segment`).
- [ ] **Step 2: Run them and see them fail; implement; run the gate and the SDK gate.**
- [ ] **Step 3: Add the two-app proof to `deploy/e2e.py`** (`events_reach_subscribers(publisher, subscriber, third)`):
  - the subscriber subscribes; a publish answers `copies == 1`; the receiver gets `kind` `event`, `sender` the
    publisher, `name` the event, and `verify` passes with the subscriber's `Doorman`;
  - `deliveries.list(publication=<id>)` shows the copy to the publisher; the subscriber cannot read it (404);
  - the third app, not listed, subscribing gets the same 404 as for an event that does not exist;
  - a publish of an undeclared event is 422;
  - after `unsubscribe`, a publish answers `copies == 0` and `skipped == 0`;
  - a full queue (inside the container, the cap of the running code is not changed: 1,000 pending rows from the
    publisher to the subscriber are written straight into `deliveries` with a far retry time, then removed): a
    publish answers 200 with `copies == 0`, `skipped == 1`, `charged == {}`; a second subscriber added first gets
    its copy (`copies == 1`, `skipped == 1`); `in_loki` shows the skip line in the publisher's and the subscriber's
    streams, without the payload's marker text;
  - with a copy waiting (the subscriber's endpoint on `/fail`), the publisher updates its definition to drop the
    subscriber from the list: within 45 seconds the copy is `cancelled`.
- [ ] **Step 4: Add the four `Events` methods to `deploy/sdk_e2e.py`. Run the stack gates and the docs gate.**
- [ ] **Step 5: Commit** `feat: events through the routes and the SDK`

CI: nothing new.

---

## Part 5: Where the features meet

### Task 15: Paying for a send, and refunds

**Files:**
- Modify: `app/modules/relay/adapters/db_queue.py`, `app/modules/relay/application/ports/queue.py`
  (`refund_publications`), `services/dispatch_service.py`, `tests/fakes/relay.py`, `deploy/e2e.py`
- Test: `tests/modules/relay/adapters/test_db_queue.py`, `tests/modules/relay/application/test_send_jobs.py`,
  `test_publish_event.py`, `test_sweep_queue.py`

**Interfaces:**
- Consumes: `take`, `give` of `platform/sql/balances.py` (Task 3).
- Produces: `Queue.accept` and `Queue.publish` take `spend` from the **sender's** balances in their own transaction
  (`take(..., skip_missing=True)`): once for each job, once for a publish. Every statement that makes a job `failed`,
  `expired` or `cancelled` gives its `spent` back in the same transaction and sets `refunded`
  (`give(..., skip_missing=True)`). `Queue.refund_publications(now: int) -> int`, called by the sweep, refunds each
  publication whose copies are all final with none `delivered`, once.

- [ ] **Step 1: Write the failing tests.**
  - Use-case rows (the fake queue holds balances): "the balance exists and has enough": `Sent(ids, {"labels": 1})`;
    "three targets are charged three times": `{"labels": 3}`; "the balance does not exist": `charged == {}` and the
    job is queued; "the balance is short": `Short(retry_after)` and nothing queued; "several balances, one short":
    `Short`, none touched; "a publish is charged once, whatever the copies"; "a publish with no subscriber charges
    nothing"; "a publish with one subscriber skipped and one copy made is charged once"; "a publish whose every
    subscriber was skipped charges nothing, and a short balance does not refuse it"; "the same key again charges
    nothing more".
  - Adapter (SQLite): `test_the_charge_and_the_job_are_one_transaction` (a failure after the take, before the
    insert, leaves the balance as it was and no row; the reverse too);
    `test_a_failed_an_expired_and_a_cancelled_job_each_give_the_credits_back_once` (running the sweep twice, and
    cancelling twice, moves the balance once); `test_a_refund_never_passes_capacity`;
    `test_a_refund_to_a_deleted_balance_is_dropped`; `test_a_delivered_job_is_not_refunded`;
    `test_a_publication_is_refunded_only_when_every_copy_is_final_and_none_was_delivered` (two copies: failed and
    pending → nothing; failed and delivered → nothing; failed and expired → once);
    `test_balances_are_locked_in_name_order` (the statement's order for `{"b": 1, "a": 1}` is `a` then `b`).
- [ ] **Step 2: Run them and see them fail; implement; run the gate.**
- [ ] **Step 3: Add the live proof to `deploy/e2e.py`** (`sends_are_paid_for(app)`): a balance `sends:<run>` of 2,
  `Never()`; a send with `spend` is charged 1 and the balance reads 1; 20 sends at once with `spend` of 1: exactly
  one more is accepted, the rest are 402, and the balance never reads below 0; a send naming a balance that does not
  exist is accepted with `charged == {}`; a paid job that is cancelled puts the credit back, and cancelling it again
  does not; a paid job that fails its way to `expired` (`max_wait=1`) puts it back.
- [ ] **Step 4: Run the stack gates. Commit** `feat: paying for a send, and refunds`

CI: nothing new.

### Task 16: Pace, disable and cut-off, and the log lines

**Files:**
- Modify: `app/modules/relay/application/services/dispatch_service.py`, `adapters/db_queue.py`
  (`Claiming.paced`, `Claiming.wait`), `tests/fakes/relay.py`, `app/bootstrap/wiring.py` (the API's
  `LokiOutcomes`), `deploy/e2e.py`
- Test: `tests/modules/relay/application/test_claim_deliveries.py`, `test_sweep_queue.py`,
  `tests/modules/relay/adapters/test_db_queue.py`

**Interfaces:**
- Consumes: `Peer.address` (the endpoint's `pace`), `take` of Task 3, `Outcomes` (Task 8).
- Produces: in a claim, a candidate whose endpoint has a `pace` takes 1 from the **receiver's** balance of that name
  before it is taken: short, the delivery stays `pending`, its attempts unchanged, its retry time moved to the wait
  the balance gives (60 seconds when it gives none); no such balance, no pacing.

- [ ] **Step 1: Write the failing tests.**
  - Claim rows: "a paced endpoint with credit delivers and takes one for each attempt"; "a paced endpoint that is
    short waits, and that is not an attempt"; "a pace that names no balance does not pace"; "a paced delivery that
    waits past its `max_wait` expires" (sweep); "a retry takes one again".
  - Sweep and claim rows for the table "How the features meet": "a disabled sender's pending deliveries are
    cancelled and refunded"; "a secret renewal cancels nothing: a delivery accepted before the cut-off is still
    claimed"; "a disabled receiver's deliveries wait, and expire as usual"; "a disabled app's balances and
    subscriptions are kept".
  - `test_every_final_status_is_recorded_once_for_both_apps_and_never_the_payload`: through one delivery of each
    final status, `Outcomes.record` was called once with a `Record` (which has no payload field).
- [ ] **Step 2: Run them and see them fail; implement; run the gate.**
- [ ] **Step 3: Add the live proof to `deploy/e2e.py`** (`the_features_meet(app, other, switch)`):
  - pace: the app's endpoint has `pace="hooks:<run>"`, a balance of 1, `Never()`; two jobs: one is delivered, the
    other stays `pending` with 0 attempts; after `give` of 1 it is delivered;
  - with jobs waiting (endpoint on `/fail`), the operator renews the app's secret: the jobs are still tried
    (attempts rise); a send on the old token is refused and the SDK's retry on a new token is accepted;
  - the operator disables the sender: its send is 401, and within 45 seconds its pending jobs are `cancelled` (read
    after re-enabling) and their credits are back;
  - the operator disables a receiver: a job sent to it stays `pending` with 0 attempts; after enabling, it is
    delivered;
  - `in_loki('{app="<sender>"}')` and `in_loki('{app="<receiver>"}')` each hold one line with the delivery's ID and
    `"status": "delivered"`, and no line holds the payload's marker text;
  - sign-in and a permission check answer as before while 200 jobs wait for `/slow`.
- [ ] **Step 4: Run every gate. Commit** `feat: pace, disable and cut-off, and the delivery log lines`

CI: nothing new.

---

## Part 6: Rules and documents

### Task 17: Draft the rule wording for the owner

**Files:**
- Modify: `docs/rules/proposed.md` only. `docs/rules/invariants.md` and `docs/rules/lean/` are not touched.

Wording only. Every entry is marked **Proposed, not approved**; nothing is applied to `invariants.md`, and no proof
is written, until the owner approves the words.

- [ ] **Step 1: Update the page's status paragraph** to say that a new set is waiting: the rewordings and new rules
  for the queue and credits (spec: "Rules, profile and deployment").
- [ ] **Step 2: Write a section "Proposed 2026-12-05: the queue and credits"** with, for each rule, the full new
  text in the page's form (Given / When / Then; **From**; **Code** with the tests that hold it; **Needs**):
  - **R-INV-07**: the sender is always the app the token names; a request may name a *target* app or a *publisher*,
    and reaches it only through R-INV-08.
  - **R-INV-08**: no app reads or changes another's roles, members, items, grants, definition, logs, **balances,
    deliveries or subscriptions**; one app reaches another only by a delivery the receiving app declared it accepts
    from that sender, or an event its publisher listed the subscriber for; a sender cannot tell "no such app" from
    "not allowed".
  - **R-INV-10**: a send, a publish and a subscription are read again against the disabled flag and the cut-off as
    they are written, without the lock (as a log push, X9); credit calls are checked at the door only, so one
    admitted just before a disable may land just after; a delivery accepted before a secret renewal is still
    delivered after it; after a disable, no delivery of the disabled sender is attempted, and its waiting ones are
    cancelled and refunded within 30 seconds.
  - **R-INV-11**: the delivery result line is doorman's own and is written whatever the app's state.
  - **R-INV-25**: removing a job name, an event or a listed app is allowed and cancels what waited because of it;
    removing an endpoint an `accepts` entry names is refused.
  - **R-INV-32**: a payload may carry a user ID of someone who is not the receiver's member; that is the sender's
    doing.
  - **R-INV-33**: two more kinds counted apart: sends (600 a minute per app) and credit calls (6,000 per app, 12,000
    per address). A receiver's waiting caps refuse a send (429) and, for a publish, skip only that subscriber.
  - **R-INV-37**, **R-P-31**: payloads, callback tokens and the `doorman-callbacks` secret are never in a log, an
    error or a `repr`.
  - **R-A9**: receivers check callback tokens as documented (the six checks) or with the SDK's `deliveries.verify`.
  - **R-A10**: the `doorman-callbacks` client and the `callback-<app>` scopes are as deployed and as registration
    made them.
  - **P-34 Delivery only with consent.** It also says: a publish makes a copy for every subscriber the publisher
    lists whose queue has room, and a subscriber left out for a full queue is logged for both apps, never silently. **P-35 No charge without a job, and no job without the charge.**
    **P-36 A refund at most once, never above capacity.** **P-37 A balance is never above its capacity, and never
    below zero but by `charge`.** **P-38 `delivering` is never dropped: only a result or a run-out lease moves it.**
- [ ] **Step 3: Record under "Holes and contradictions"** the nine items of this plan's "Design gaps", each with the
  reading the code follows, as H-15 onward, status "Decided 2026-12-05" (the owner confirmed the readings; the one
  on a publish and a full queue is the owner's own decision).
- [ ] **Step 4: Check every test name the draft cites exists** (`uv run pytest --collect-only -q | grep <name>`).
- [ ] **Step 5: Commit** `docs: proposed rule wording for the queue and credits`

CI: nothing new.

### Task 18: The guide, the README and the example

**Files:**
- Create: `docs/guide/guide/credits.md`, `docs/guide/guide/jobs-and-events.md`
- Modify: `mkdocs.yml` (nav), `docs/guide/guide/definition.md`, `docs/guide/reference/python-client.md`,
  `docs/guide/operators.md`, `docs/guide/index.md`, `README.md`, `clients/python/README.md`, `examples/notes/app.py`,
  `examples/notes/README.md`, `docs/guide/getting-started/build-an-app.md`

- [ ] **Step 1: Write `credits.md`**: the four calls of the spec's example, the table of calls, the refill modes with
  the 36-second example, `create` at every start, a debt, keys, the limits. Short tables, as `logs.md`.
- [ ] **Step 2: Write `jobs-and-events.md`**: what an app declares; `send`, `publish`, `subscribe`; the webhook route
  with `deliveries.verify(headers, body)` and "answer 2xx quickly, work afterwards"; the statuses; retries and
  `max_wait`; at-least-once and comparing delivery IDs; `spend` and `pace`; the pattern the spec names (send after
  your database commit, retry with the same `key`); `ALLOW_LOCAL_CALLBACKS` for a developer's machine.
- [ ] **Step 3: Update the rest.** `definition.md`: three rows (`endpoints`, `accepts`, `publishes`).
  `python-client.md`: table rows for `doorman.credits`, `doorman.jobs`, `doorman.events`, `doorman.deliveries`; the
  limits table; `:::` entries for every new exported class. `operators.md`: the `dispatcher` service, the new `.env`
  value, that the realm is read only on empty data. `README.md`: "What an app can call" (the new routes), the limits
  paragraph (every limit of this plan's table), "Several copies of doorman" (dispatchers: any number; 4 in flight per
  receiver across all of them; 20 threads and a token cache per process; the sweep runs in one at a time), "Run it"
  (the new secret).
- [ ] **Step 4: The example, kept tiny.** `examples/notes/app.py` gains an endpoint
  `"jobs": "http://notes:9100/hooks/jobs"`, `accepts={"note-shared": "jobs"}`, a `doorman.jobs.send("notes",
  "note-shared", {"note": id})` in `share`, and a `POST /hooks/jobs` route that calls
  `doorman.deliveries.verify(request.headers, await request.body())` and logs the delivery's ID: under 20 lines
  added. `build-an-app.md` gets one short step for it.
- [ ] **Step 5: Run** `uv run ruff check && uv run ruff format --check app tests deploy examples` and
  `uv run --group docs mkdocs build --strict`. Expected: no warning.
- [ ] **Step 6: Commit** `docs: the guide for credits, jobs and events`

CI: nothing new.

---

## After the build: the owner's standing process

In this order; none of it is a task for the implementing subagents above.

1. **The full tests**: the gate, the SDK gate, the docs gate and the stack gates, all green on one tree.
2. **An audit** by fresh reviewers, with the project's audit checklists, over the whole change; findings are fixed
   and step 1 is run again.
3. **`uv run xarch check --strict`, then `xarch review`** on the changed files. The owner runs the review; nobody
   else searches for or sets its key.
4. **The owner approves the rule wording** drafted in Task 17. Only then is it
   applied to `docs/rules/invariants.md`.
5. **Lean 4 proofs** (Fable) of the approved rules. The existing models in `docs/rules/lean/` need new steps for what
   these features add (sending, delivering, cancelling, taking and returning credits), not only new theorems. CI
   checks every `.lean` file in that folder, so a new file is picked up by itself.
6. **The full tests again.**

## Self-review notes

- Spec coverage: every section maps to a task (Credits 1 to 5; "What an app declares" 6; "Security" tokens 7, address
  checks 8 and 10; "Calls" 8, 11, 13, 14; "Delivery" 8 to 12; "How the features meet" 15, 16; "If something fails"
  2, 3, 9, 10, 12; "Rules" 17; guide and README 18). "Users and permissions", "Removing a member" and "Sign-in,
  sessions, branding, members only" need no code: nothing here touches them, and Task 16's last proof checks it.
- The five Review Focus lines have their tests in Tasks 1, 3, 7, 8, 10 and 11.
