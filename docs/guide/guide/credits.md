# Credits

Your app keeps named balances of credits in doorman, and doorman refills them over time. doorman stores numbers only:
your app decides what a credit is worth, and takes some before it acts.

```python
from doorman_client import HOUR, Steady

await doorman.credits.create("ai:user-42", capacity=100, refill=Steady(100, per=HOUR))
taken = await doorman.credits.take("ai:user-42", 3)    # taken.ok, taken.left, taken.retry_after
await doorman.credits.give("ai:user-42", 3)            # put some back
await doorman.credits.charge("ai:user-42", 40)         # a cost known only afterwards
```

## The calls

| Call | Does |
|---|---|
| `create(name, capacity=, refill=Never(), start=None)` | Makes the balance, holding `capacity` unless `start` says less. One that exists takes the new settings and keeps its amount ([below](#create-at-every-start)) |
| `take(name, amount=1, key=None)` | Takes `amount` if the balance holds enough, in one step. Too little is an answer, not an error |
| `give(name, amount, key=None)` | Adds `amount`, never above the capacity |
| `charge(name, amount, key=None)` | Subtracts `amount` whatever the balance holds: it may go below zero |
| `read(name)` | A `Balance`: `name`, `amount`, `capacity`, `refill`, as of now |
| `list(prefix="", after=None)` | One page of up to 100 of the app's balances, in name order |
| `delete(name)` | Removes the balance; a name doorman does not hold is passed over |

- Every call but `list` takes one name or a list of up to 100. `take`, `give` and `charge` also take a mapping,
  `{name: amount}`. With several, doorman does all of them or none.
- A name is 1 to 200 characters, with no control characters. doorman gives it no meaning, and no other app sees it.
- A capacity is 1 to 1,000,000,000,000; amounts are whole numbers from 1 to 1,000,000,000,000.
- A name doorman does not hold raises `DoormanError` with status 404 for `take`, `give`, `charge` and `read`, so a
  misspelled name never passes for an empty balance. Taking more than the capacity is a 422.

## Take

```python
taken = await doorman.credits.take({"api": 1, "exports": 10}, key=request_id)
if not taken.ok:
    raise TooBusy(retry_after=taken.retry_after)
```

| | `ok` | `left` | `retry_after` |
|---|---|---|---|
| Enough | `True`; the amount is gone | What the balance holds now | `None` |
| Too little | `False`; nothing changed | What the balance holds | Seconds until it would be enough; `None` if it never will by itself |

With a list or a mapping, `left` is `{name: amount}`, and one balance short means nothing is taken from any.

## Refill

Refill is worked out from the stored amount and time whenever a balance is touched; no timer runs. Times are doorman's
clock, in UTC.

| `refill=` | Exactly |
|---|---|
| `Never()` | Only `give` adds |
| `Steady(n, per=s)` | `n` credits every `s` seconds, one at a time: `Steady(100, per=HOUR)` adds 1 every 36 seconds. Time that has not yet earned a whole credit is kept. A full balance earns nothing and banks no time |
| `Reset(DAILY)`, `Reset(WEEKLY)`, `Reset(MONTHLY)` | Back to the capacity at 00:00 UTC each day, each Monday, or on the 1st of each month |

`per` is 1 second to a year; `MINUTE`, `HOUR`, `DAY` and `WEEK` are those numbers of seconds. A steady `n` is 1 to
1,000,000,000,000.

## Create at every start

`create` never refills a balance that exists, so an app can call it each time it starts, with the settings it wants:

| Case | What happens |
|---|---|
| Same capacity and refill | Nothing: the amount and the refill clock are untouched |
| Any setting differs | The refill earned so far is added under the old settings; then the new ones take over, and the refill clock starts now |
| The new capacity is below the amount | The amount is cut to the new capacity |
| The new capacity is above the amount | The amount stays; only refill or `give` raise it |
| `start=` | Ignored: it only says what a new balance begins with |
| A debt from `charge` | Kept as it is |

There is no separate call to change a setting: send `create` with both settings.

## A debt

`charge` may take a balance below zero. A balance below zero refuses every `take` until it is back to enough: under
`Steady` the refill pays the debt off, under `Never` only `give` does, and a `Reset` wipes it.

## Keys

`key`, on `take`, `give` and `charge`, makes a call safe to send again: the same app and key within 24 hours gets the
first call's answer and changes nothing. A take that was short is not kept, so its key can be sent again. The keys are
the app's own, one set for all three calls, each 1 to 100 characters.

## List every balance

`list` returns one page. While a page holds 100, pass its last name as `after` for the next one:

```python
page = await doorman.credits.list(prefix="user:")
balances = list(page)
while len(page) == 100:
    page = await doorman.credits.list(prefix="user:", after=page[-1].name)
    balances += page
```

`prefix` is matched as written: case counts.

## Limits

| What | Limit |
|---|---|
| Credit calls, per app | 6,000 a minute, counted apart from every other call; each distinct name of a call counts once, a page of `list` once |
| Credit calls, per client address | 12,000 a minute |
| Names in one call | 100 |
| Balances per app | 1,000,000; creating one more is refused (422) |

Over a limit the answer is 429, with `retry_after`. A job or an event can also be paid for from a balance: see
[Jobs and events](jobs-and-events.md#pay-for-a-send).
