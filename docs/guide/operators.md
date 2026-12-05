# For operators

An operator runs doorman and decides which apps may use it. An operator is a Keycloak user with the realm role
`doorman-admin`; on the local stack, `demo` is one (its password is `DEMO_USER_PASSWORD` in the checkout's `.env`).

## Start the stack

At the root of the doorman checkout:

```sh
cp .env.example .env                                     # first time only; fill in every value
docker compose up -d --build
uv run --project clients/python python deploy/e2e.py     # optional: an end-to-end check, about a minute
```

The repository's README has the rest: the addresses, and what to do after pulling onto an older database.

### Once, on a realm made before branding and members-only sign-in

Keycloak reads its realm file only when it first creates the realm. On an older realm, every account can sign in to
every app, and the sign-in pages carry no branding, until you run, once, at the checkout's root, with the stack up:

```sh
uv run --project clients/python python deploy/keycloak/members_only.py
```

It signs in as Keycloak's administrator (`KEYCLOAK_ADMIN_PASSWORD` from `.env`), adds only what is missing, and
changes nothing when run again.

## Let an app in

Issue a one-time registration token for the app's name, and hand it to its developer privately:

```sh
uv run doorman issue-token notes
```

Run it wherever `doorman-client` is installed: in the app's folder, or at the checkout's root with
`uv run --project clients/python doorman issue-token notes`. It asks for your user name and password (or reads
`DOORMAN_OPERATOR` and `DOORMAN_OPERATOR_PASSWORD`), and shows the token. The token registers only that name, once,
within 24 hours; the developer then runs `doorman register` ([Your app's definition](guide/definition.md)).

A name already registered gets no token (409), and nor does a name another app uses as its branding title: the answer
names that app, which must change its title (`doorman update`; a disabled app must be enabled first) before the name
can be registered.

## Disable, enable, renew a secret

There is no command for these; they are calls on `Operator`, from a short script or a Python shell:

```python
import asyncio
from getpass import getpass

from doorman_client import Operator


async def main() -> None:
    async with Operator("demo", getpass()) as operator:
        await operator.disable("notes")              # False: refused at once, in doorman and Keycloak
        await operator.enable("notes")               # True: its tokens from before stay refused
        secret = await operator.renew_secret("notes")  # the old secret stops working


asyncio.run(main())
```

Hand a renewed secret to the app's developer without printing it: the app and its Alloy need it, and a restart.

**If an app's secret has leaked:** disable it, renew the secret, then enable it. Then look at
`await doorman.members.list()` and `await doorman.items.grants()` (as the app) for what the holder changed.

The repository's README covers the rare cases: a registration stuck at 409 ("If a registration fails"), a disable or
renewal that answers 503 ("Cut an app off"), and clearing a rate-limit counter.
