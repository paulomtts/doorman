"""Every route doorman serves, called through the Python SDK alone, against the local Compose stack; registration by the
`doorman register` command.

    uv run --project clients/python python deploy/sdk_e2e.py

It reads local secrets from .env into variables and never prints one. It makes two throwaway apps, `sdk-<run>` and
`sdk-<run>-b`, and four throwaway accounts, `sdk-ana-<run>@example.com`, `sdk-bo-<run>@example.com`,
`sdk-cy-<run>@example.com` and `sdk-dee-<run>@example.com`, and disables both apps at the end. Only setting a password
and signing in, which a browser does, go to Keycloak directly. It registers twice: run it at most five times a minute.
"""

import asyncio
import os
import secrets
import stat
import subprocess
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from doorman_client import (
    DAY,
    Balance,
    Definition,
    DeliveryStatus,
    Doorman,
    DoormanError,
    Grant,
    LogLine,
    NotAllowed,
    Operator,
    Published,
    Reset,
    Steady,
    Subscription,
    Take,
    Unauthenticated,
)
from doorman_client.settings import read_env_file
from e2e import CALLBACK, DOORMAN, ENV, KEYCLOAK, REALM, Receiver, admin_headers, in_loki, sign_in

OUTSIDER = "00000000-0000-0000-0000-000000000001"

failures: list[str] = []
APP = """
from doorman_client import Accept, Definition, Doorman, Endpoint

DEFINITION = Definition(
    name="{name}",
    redirect_uris=["{callback}"],
    home_url="http://localhost:9999/",
    resources={{"invoice": ["view", "edit"]}},
    roles={{"viewer": ["invoice:view"], "editor": ["invoice:view", "invoice:edit"]}},
    endpoints={{
        "jobs": "http://doorman:9200/ok",
        "failing": "http://doorman:9200/fail",
        "paced": Endpoint("http://notes:9100/hooks", pace="hooks"),
    }},
    accepts={{"print-label": "jobs", "reprint": "failing", "refund": Accept("paced", from_apps=["crm", "billing"])}},
    publishes={{"order-shipped": ["crm", "billing", "{name}"]}},
)
doorman = Doorman(DEFINITION, doorman_url="{doorman}", realm_url="{realm}")
"""


def expect(what: str, got: object, wanted: object) -> None:
    ok = got == wanted
    sys.stdout.write(f"{'ok  ' if ok else 'FAIL'} {what}" + ("" if ok else f": got {got!r}, wanted {wanted!r}") + "\n")
    if not ok:
        failures.append(what)


async def refused(call: object) -> int | None:
    """The status of the `DoormanError` the call raises, or `None` if it raises none."""
    try:
        await call
    except DoormanError as error:
        return error.status
    return None


def set_password(user_id: str, email: str, password: str) -> None:
    """What the person does from the setup email, done as Keycloak's administrator."""
    headers, base = admin_headers(), f"{KEYCLOAK}/admin/realms/doorman/users/{user_id}"
    account = {"firstName": "Sdk", "lastName": "Test", "email": email, "emailVerified": True, "requiredActions": []}
    httpx.put(base, json=account, headers=headers).raise_for_status()
    reset = {"type": "password", "value": password, "temporary": False}
    httpx.put(f"{base}/reset-password", json=reset, headers=headers).raise_for_status()


def register_by_command(folder: Path, token: str) -> tuple[int, str]:
    command = [str(Path(sys.executable).parent / "doorman"), "register", "sdkapp:doorman", "--token", token]
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=120, check=False)
    return done.returncode, done.stdout + done.stderr


async def main() -> None:
    run = secrets.token_hex(3)
    name, ana_email, bo_email = f"sdk-{run}", f"sdk-ana-{run}@example.com", f"sdk-bo-{run}@example.com"
    sys.stdout.write(f"throwaway app {name}, accounts {ana_email} and {bo_email}\n")
    operator = Operator("demo", ENV["DEMO_USER_PASSWORD"], doorman_url=DOORMAN, realm_url=REALM, env_file=None)
    probe = Doorman(client_id="sdk-probe", doorman_url=DOORMAN, realm_url=REALM, env_file=None)
    expect("health", await probe.health(), True)

    issued = await operator.issue_token(name)
    expect("a registration token is issued for the name", (issued.name, "token" in repr(issued)), (name, False))
    expect("an unsafe app name is refused before sending", await refused_value(operator.disable("../registration-tokens")), True)

    folder = Path(tempfile.mkdtemp(prefix="sdk-e2e-"))
    try:
        (folder / "sdkapp.py").write_text(APP.format(name=name, callback=CALLBACK, doorman=DOORMAN, realm=REALM))
        (folder / ".env").write_text("APP_NAME=kept\n# a comment\n")
        code, shown = register_by_command(folder, issued.token)
        env = folder / ".env"
        secret = read_env_file(env).get("DOORMAN_CLIENT_SECRET", "")
        expect("doorman register succeeds", code, 0)
        expect("it writes the secret to .env, keeping the other lines", env.read_text().splitlines()[:2], ["APP_NAME=kept", "# a comment"])
        expect("the secret is there", len(secret) > 10, True)
        expect(".env is readable by its owner only", stat.S_IMODE(env.stat().st_mode), 0o600)
        expect("neither the secret nor the token is shown", secret in shown or issued.token in shown, False)
        again, said = register_by_command(folder, issued.token)
        expect("a second register refuses, as .env has a secret", (again, "already" in said), (1, True))

        sys.path.insert(0, str(folder))
        os.chdir(folder)
        import sdkapp

        os.chdir(Path(__file__).parents[1])
        doorman: Doorman = sdkapp.doorman
        expect("the app reads its secret from .env", doorman.has_secret, True)
        await sdk_calls(doorman, operator, sdkapp.DEFINITION, name, ana_email, bo_email, run, folder)
    finally:
        os.chdir(Path(__file__).parents[1])
        subprocess.run(["rm", "-rf", str(folder)], check=False)
    expect("disable the throwaway app at the end", await operator.disable(name), False)
    expect("disable the second throwaway app at the end", await operator.disable(f"{name}-b"), False)
    if failures:
        sys.stdout.write(f"\n{len(failures)} failed: {', '.join(failures)}\n")
        sys.exit(1)
    sys.stdout.write("\nall passed\n")


async def refused_value(call: object) -> bool:
    try:
        await call
    except ValueError:
        return True
    return False


async def sdk_calls(
    doorman: Doorman, operator: Operator, definition: Definition, name: str, ana_email: str, bo_email: str, run: str, folder: Path
) -> None:
    async with doorman:
        expect("the definition reads back as registered", await doorman.definition.read(), definition)
        expect("and matches the code", await doorman.definition.matches(), True)
        held = await doorman.definition.read()
        expect(
            "endpoints, accepts and publishes read back",
            (held.endpoints, held.accepts, held.publishes),
            (definition.endpoints, definition.accepts, definition.publishes),
        )
        more = {**definition.endpoints, "more": "http://localhost:9999/hooks/more"}
        added = Definition(
            name,
            definition.redirect_uris,
            definition.resources,
            definition.roles,
            definition.home_url,
            endpoints=more,
            accepts=definition.accepts,
            publishes=definition.publishes,
        )
        async with Doorman(added, doorman_url=DOORMAN, realm_url=REALM, env_file=folder / ".env") as changed:
            expect("an endpoint added in code only no longer matches", await changed.definition.matches(), False)
        wider = Definition(
            name, definition.redirect_uris, definition.resources, {**definition.roles, "auditor": ["invoice:view"]}, definition.home_url
        )
        await doorman.definition.update(wider)
        expect("an update is read back", "auditor" in (await doorman.definition.read()).roles, True)
        command = [str(Path(sys.executable).parent / "doorman"), "update", "sdkapp:doorman"]
        done = subprocess.run(command, cwd=folder, capture_output=True, text=True, timeout=120, check=False)
        expect("doorman update sends the code's definition again", (done.returncode, await doorman.definition.matches()), (0, True))

        ana = await doorman.members.invite(ana_email, ["viewer"])
        password = secrets.token_urlsafe(18)
        set_password(ana, ana_email, password)
        person = sign_in(name, read_env_file(folder / ".env")["DOORMAN_CLIENT_SECRET"], ana_email, password)
        user = await doorman.verify(person)
        expect("verify gives the member", (user.user_id, sorted(user.roles)), (ana, ["member", "viewer"]))
        expect("a bad token is Unauthenticated", await refused(doorman.verify("junk")), 401)

        await doorman.items.register("invoice", "1")
        await doorman.items.register("invoice", "2", owner=user, role="editor")
        expect("can: the owner's role on the item", await doorman.items.can(user, "invoice:edit", "2"), True)
        again = doorman.items.register("invoice", "2", owner=user, role="editor")
        expect("registering with its owner again changes nothing", await refused(again), None)
        taken = doorman.items.register("invoice", "2", owner=user, role="viewer")
        expect("registering an item that has grants, for a role not held, is a conflict", await refused(taken), 409)
        expect("and the item and its grant stay", await doorman.items.can(user, "invoice:edit", "2"), True)
        expect("can: not on another item", await doorman.items.can(ana, "invoice:edit", "1"), False)
        expect("can: the app-wide role", await doorman.items.can(ana, "invoice:view", "1"), True)
        expect("can: an unregistered item is no", await doorman.items.can(ana, "invoice:view", "nope"), False)
        both = ["invoice:view", "invoice:edit"]
        may = await doorman.items.can(user, both, "2")
        expect("can with a list: every one held is a yes", (may, bool(may)), ({"invoice:view": True, "invoice:edit": True}, True))
        may = await doorman.items.can(ana, both, "1")
        expect("can with a list: some held is not a yes", (may, bool(may)), ({"invoice:view": True, "invoice:edit": False}, False))
        for item in ("1", "2", "nope"):
            singles = {permission: await doorman.items.can(ana, permission, item) for permission in both}
            expect(f"can with a list agrees with single checks on item {item}", await doorman.items.can(ana, both, item), singles)
        expect(
            "can with a list: an unknown action fails the whole request",
            await refused(doorman.items.ask(ana, ["invoice:view", "invoice:fly"], "1")),
            422,
        )
        outsider = "00000000-0000-0000-0000-000000000001"
        expect(
            "can with a list: someone not a member holds nothing", await doorman.items.can(outsider, both, "1"), dict.fromkeys(both, False)
        )
        expect("require: allowed", (await doorman.require(person, "invoice:view", "1")).user_id, ana)
        expect("require: not allowed", await refused_type(doorman.require(person, "invoice:edit", "1")), NotAllowed)
        expect("require: an unregistered item", await refused_type(doorman.require(person, "invoice:view", "nope")), NotAllowed)
        expect("require: a bad token", await refused_type(doorman.require("junk", "invoice:view", "1")), Unauthenticated)
        await doorman.items.grant("invoice", "1", ana, "editor")
        expect("grant", await doorman.items.can(ana, "invoice:edit", "1"), True)
        for number in range(3, 6):
            await doorman.items.register("invoice", str(number))
        editable = [item async for item in doorman.items.visible_to(user, "invoice:edit", page_size=1)]
        expect("visible_to walks every page", sorted(editable), ["1", "2"])
        viewable = [item async for item in doorman.items.visible_to(user, "invoice:view", page_size=2)]
        expect("visible_to with the app-wide role", sorted(viewable), ["1", "2", "3", "4", "5"])
        expect(
            "grants lists them",
            {g for g in await doorman.items.grants() if g.user_id == ana},
            {Grant("invoice", "1", ana, "editor"), Grant("invoice", "2", ana, "editor")},
        )
        await doorman.items.revoke("invoice", "1", ana, "editor")
        expect("revoke", await doorman.items.can(ana, "invoice:edit", "1"), False)
        await doorman.items.delete("invoice", "2")
        expect("delete takes the item and its grants", [i async for i in doorman.items.visible_to(ana, "invoice:edit")], [])
        expect("an unsafe item ID is refused before sending", await refused_value(doorman.items.register("invoice", "../x")), True)

        await doorman.members.add_role(ana, "editor")
        members = {member.user_id: member for member in await doorman.members.list()}
        expect("add_role, seen in the member list", sorted(members[ana].roles), ["editor", "member", "viewer"])
        await doorman.members.remove_role(ana, "editor")
        bo = await doorman.members.invite(bo_email)
        await doorman.members.remove(bo)
        members = {member.user_id: member for member in await doorman.members.list()}
        expect("remove_role and remove", (sorted(members[ana].roles), bo in members), (["member", "viewer"], False))

        await list_calls(doorman, operator, definition, name, person, user, run)
        await credit_calls(doorman, run)
        await job_calls(doorman, name)
        await event_calls(doorman, name, run)

        marker = f"sdk-line-{run}"
        await doorman.logs.send([marker, LogLine(f"{marker} dated", datetime.now(UTC))], service="sdk")
        found = []
        for _ in range(20):
            found = in_loki(f'{{app="{name}"}} |= "{marker}"')
            if found:
                break
            time.sleep(2)
        expect("logs.send lines land under the app's name", {s["stream"].get("service") for s in found}, {"sdk"})

        expect("disable", await operator.disable(name), False)
        expect("a disabled app is refused", await refused(doorman.items.register("invoice", "6")), 401)
        expect("a disabled app's list check is refused", await refused(doorman.items.ask(ana, ["invoice:view"], "1")), 401)
        expect("a disabled app's call with a list is refused", await refused(doorman.items.register("invoice", ["20", "21"])), 401)
        expect("enable", await operator.enable(name), True)
        await doorman.items.register("invoice", "6")
        allowed = await doorman.items.can(ana, "invoice:view", "6")
        expect("after enabling, the SDK fetches a token newer than the cut-off by itself", allowed, True)

        renewed = await operator.renew_secret(name)
        expect("the old secret stops working", await refused(doorman.items.register("invoice", "7")), 401)
        doorman.use_secret(renewed)
        await doorman.items.register("invoice", "7")
        expect("the renewed secret works", await doorman.items.can(ana, "invoice:view", "7"), True)
        await doorman.items.register("invoice", ["22", "23"])
        expect("a call with a list after a renewal lands on a newer token", await doorman.items.can(ana, "invoice:view", "23"), True)
        held = await doorman._tokens.get()
        await operator.disable(name)
        await operator.enable(name)
        cut_off = await doorman.items.ask(ana, ["invoice:view"], "7")
        expect(
            "a list check on a token from before the cut-off is sent again with a newer one",
            (cut_off, held != await doorman._tokens.get()),
            ({"invoice:view": True}, True),
        )
        held = await doorman._tokens.get()
        await operator.disable(name)
        await operator.enable(name)
        await doorman.items.register("invoice", "8")
        expect(
            "a token held across a disable and enable is replaced, and the call sent once more", held != await doorman._tokens.get(), True
        )
        await doorman.members.remove(ana)


async def list_calls(doorman: Doorman, operator: Operator, definition: Definition, name: str, person: str, user: object, run: str) -> None:
    """Each call that takes a list, against the stack: one request, the same effect and refusals as the single calls,
    checked first, bounded, counted per entry, and kept to its own app."""
    ana = user.user_id
    cy_email, dee_email = f"sdk-cy-{run}@example.com", f"sdk-dee-{run}@example.com"
    invited = await doorman.members.invite([cy_email, dee_email.upper(), dee_email], "viewer")
    cy, dee = invited[cy_email], invited[dee_email]
    expect(
        "invite with a list answers each address as given, one account per address", (len(invited), invited[dee_email.upper()]), (3, dee)
    )
    members = {member.user_id: member for member in await doorman.members.list()}
    expect("each address invited with the roles", (sorted(members[cy].roles), sorted(members[dee].roles)), (["member", "viewer"],) * 2)

    await doorman.items.register("invoice", ["10", "11", "12", "10"], owner=user, role="editor")
    owned = {item: await doorman.items.can(ana, "invoice:edit", item) for item in ("10", "11", "12")}
    expect("register with a list grants the owner on each item", owned, dict.fromkeys(("10", "11", "12"), True))

    await doorman.items.grant("invoice", "10", [cy, dee], ["editor", "viewer"])
    for person_id in (cy, dee):
        for role in ("editor", "viewer"):
            await doorman.items.grant("invoice", "11", person_id, role)
    granted = {
        item: {(g.user_id, g.role) for g in await doorman.items.grants() if g.item_id == item and g.user_id != ana} for item in ("10", "11")
    }
    expect("grant with lists does what the single grants do", (granted["10"] == granted["11"], len(granted["10"])), (True, 4))

    expect(
        "one non-member in a list refuses the whole grant",
        await refused(doorman.items.grant("invoice", "12", [cy, OUTSIDER], "editor")),
        422,
    )
    expect("and nothing was granted", await doorman.items.can(cy, "invoice:edit", "12"), False)
    expect("one unknown item refuses the whole delete", await refused(doorman.items.delete("invoice", ["12", "no-such-item"])), 422)
    expect("and nothing was deleted", await doorman.items.can(ana, "invoice:edit", "12"), True)
    expect(
        "one undeclared role refuses the whole role change",
        await refused(doorman.members.add_role(cy, ["editor", "no-such-role"])),
        422,
    )

    expect("require with a list: every one held", (await doorman.require(person, ["invoice:view", "invoice:edit"], "10")).user_id, ana)
    expect(
        "require with a list: one missing", await refused_type(doorman.require(person, ["invoice:view", "invoice:edit"], "1")), NotAllowed
    )
    expect("require with an empty list is an error, never a pass", await refused_value(doorman.require(person, [], "10")), True)

    await doorman.items.revoke("invoice", "10", [cy, dee], ["editor", "viewer"])
    left = {(p, r) for p in (cy, dee) for r in ("invoice:edit", "invoice:view") if await doorman.items.can(p, r, "10")}
    expect("revoke with lists takes every role; the app-wide viewer role stays", left, {(cy, "invoice:view"), (dee, "invoice:view")})
    await doorman.items.revoke("invoice", "10", [cy, dee], ["editor", "viewer"])
    again = {(p, r) for p in (cy, dee) for r in ("invoice:edit", "invoice:view") if await doorman.items.can(p, r, "10")}
    expect("revoking the same lists again is safe and changes nothing", again, left)

    await doorman.members.add_role(cy, ["editor", "viewer"])
    roles = {member.user_id: sorted(member.roles) for member in await doorman.members.list()}
    expect("add_role with a list", roles[cy], ["editor", "member", "viewer"])
    await doorman.members.remove_role(cy, ["editor", "viewer"])
    await doorman.members.remove_role(cy, ["editor", "viewer"])
    roles = {member.user_id: sorted(member.roles) for member in await doorman.members.list()}
    expect("remove_role with a list, sent twice", roles[cy], ["member"])

    raw = {"Authorization": f"Bearer {await doorman._tokens.get()}"}
    too_many = httpx.post(f"{DOORMAN}/resources/invoice/register", json={"ids": [str(n) for n in range(101)]}, headers=raw)
    pairs = {"user_ids": [f"00000000-0000-0000-0000-{n:012x}" for n in range(11)], "roles": [f"r{n}" for n in range(10)]}
    too_many_pairs = httpx.post(f"{DOORMAN}/resources/invoice/10/grant", json=pairs, headers=raw)
    as_text = httpx.post(f"{DOORMAN}/resources/invoice/register", json={"ids": "123"}, headers=raw)
    expect(
        "doorman itself refuses more than 100 changes, and text where a list belongs",
        (too_many.status_code, "100" in too_many_pairs.text, as_text.status_code),
        (422, True, 422),
    )
    expect(
        "the SDK refuses more than 100 before sending",
        await refused_value(doorman.items.delete("invoice", [str(n) for n in range(101)])),
        True,
    )

    await isolation(doorman, operator, definition, name, ana)

    await doorman.items.delete("invoice", ["10", "11", "12"])
    editable = [item async for item in doorman.items.visible_to(user, "invoice:edit")]
    expect("delete with a list takes every item and its grants", [i for i in editable if i in ("10", "11", "12")], [])
    await doorman.members.remove([cy, dee, dee])
    await doorman.members.remove([cy, dee])
    members = {member.user_id for member in await doorman.members.list()}
    expect("remove with a list, sent twice", (cy in members, dee in members), (False, False))
    again = await doorman.members.invite([cy_email], "viewer")
    expect("someone removed by a list can be invited again", again, {cy_email: cy})
    await doorman.members.remove([cy])


async def isolation(doorman: Doorman, operator: Operator, definition: Definition, name: str, ana: str) -> None:
    """A second app's calls with lists reach nothing of the first's."""
    other_definition = Definition(f"{name}-b", definition.redirect_uris, definition.resources, definition.roles, definition.home_url)
    issued = await operator.issue_token(other_definition.name)
    async with Doorman(other_definition, doorman_url=DOORMAN, realm_url=REALM, env_file=None) as other:
        await other.register(issued.token)
        expect("another app cannot delete this app's items", await refused(other.items.delete("invoice", ["10", "11"])), 422)
        await other.items.register("invoice", ["10", "11"])
        await other.items.delete("invoice", ["10", "11"])
        expect("its own items of the same IDs come and go apart", await doorman.items.can(ana, "invoice:edit", "10"), True)


async def credit_calls(doorman: Doorman, run: str) -> None:
    """Every `Credits` method, once, against the stack."""
    credits, api, jobs = doorman.credits, f"sdk:{run}:api", f"sdk:{run}:jobs"
    await credits.create([api, jobs], capacity=100, refill=Steady(10, per=DAY), start=10)
    expect("credits.create, read back", await credits.read(api), Balance(api, 10, 100, Steady(10, per=DAY)))
    expect("credits.take", await credits.take({api: 4, jobs: 1}, key=f"sdk-{run}"), Take(True, {api: 6, jobs: 9}, None))
    await credits.give(api, 3)
    expect("credits.give", (await credits.read(api)).amount, 9)
    await credits.charge([api, jobs], 20)
    expect("credits.charge goes below zero", [balance.amount for balance in await credits.read([api, jobs])], [-11, -11])
    await credits.create(jobs, capacity=5, refill=Reset("weekly"))
    expect(
        "credits.list",
        [(b.name, b.refill) for b in await credits.list(prefix=f"sdk:{run}:")],
        [(api, Steady(10, per=DAY)), (jobs, Reset("weekly"))],
    )
    await credits.delete([api, jobs])
    expect("credits.delete", (await credits.list(prefix=f"sdk:{run}:"), await refused(credits.read(api))), ([], 404))


async def settled(doorman: Doorman, id: str, done: object, seconds: float = 30) -> DeliveryStatus:
    """The delivery as `deliveries.get` reads it, once `done` says yes to it or `seconds` have passed."""
    deadline = time.monotonic() + seconds
    seen = await doorman.deliveries.get(id)
    while not done(seen) and time.monotonic() < deadline:
        await asyncio.sleep(0.25)
        seen = await doorman.deliveries.get(id)
    return seen


async def job_calls(doorman: Doorman, name: str) -> None:
    """`jobs.send` and every `Deliveries` method, against the stack: the app sends itself a job, a dispatcher delivers
    it to a receiver inside doorman's container, and the receiver's request passes `verify`."""
    payload = {"text": "ação ✓", "n": 1}
    with Receiver() as receiver:
        sent = await doorman.jobs.send(name, "print-label", payload)
        expect("jobs.send answers one ID for one app, and charges nothing", (isinstance(sent.id, str), sent.charged), (True, {}))
        seen = await settled(doorman, sent.id, lambda d: d.status == "delivered")
        expect(
            "deliveries.get: delivered on the first attempt, answered 204",
            (seen.id, seen.kind, seen.to, seen.name, seen.status, seen.attempts, seen.http_status, seen.publication),
            (sent.id, "job", name, "print-label", "delivered", 1, 204, None),
        )
        arrived = receiver.of(sent.id)
        expect("the receiver got it once", len(arrived), 1)
        if arrived:
            delivery = await doorman.deliveries.verify({"Authorization": arrived[0]["authorization"]}, arrived[0]["body"])
            expect(
                "deliveries.verify reads what arrived, the payload as sent",
                (delivery.id, delivery.kind, delivery.sender, delivery.name, delivery.payload, delivery.attempt),
                (sent.id, "job", name, "print-label", payload, 1),
            )
            expect("verify refuses the same body without its token", await refused(doorman.deliveries.verify({}, arrived[0]["body"])), 401)

        failing = await doorman.jobs.send(name, "reprint", key=f"reprint-{sent.id}")
        again = await doorman.jobs.send(name, "reprint", key=f"reprint-{sent.id}")
        expect("the same key sends once", again.id, failing.id)
        seen = await settled(doorman, failing.id, lambda d: d.status == "pending" and d.attempts == 1, 20)
        expect("a job answered 500 waits for its retry", (seen.status, seen.attempts, seen.http_status), ("pending", 1, 500))
        expect("deliveries.cancel returns its ID", await doorman.deliveries.cancel(failing.id), [failing.id])
        expect("and a second cancel nothing", await doorman.deliveries.cancel([failing.id]), [])
        both = await doorman.deliveries.get([failing.id, sent.id])
        expect(
            "deliveries.get with a list reads each, in order",
            [(d.id, d.status) for d in both],
            [(failing.id, "cancelled"), (sent.id, "delivered")],
        )
        listed = [d.id async for d in doorman.deliveries.list(status="cancelled")]
        expect("deliveries.list by status", (failing.id in listed, sent.id in listed), (True, False))
        everything = [d.id async for d in doorman.deliveries.list()]
        expect("deliveries.list holds both", {failing.id, sent.id} <= set(everything), True)


async def event_calls(doorman: Doorman, name: str, run: str) -> None:
    """Every `Events` method, against the stack: the app, listed for its own event, subscribes to it, publishes it, and
    the copy arrives at its endpoint and passes `verify`; once unsubscribed, a publish makes no copy."""
    heard, payload = f"{name}.order-shipped", {"text": "ação ✓", "run": run}
    with Receiver() as receiver:
        await doorman.events.subscribe(heard, endpoint="jobs")
        expect("events.subscribe, read back by events.subscriptions", await doorman.events.subscriptions(), [Subscription(heard, "jobs")])
        published = await doorman.events.publish("order-shipped", payload, key=f"ship-{run}")
        expect(
            "events.publish answers one copy, none skipped, nothing charged",
            (published.copies, published.skipped, published.charged),
            (1, 0, {}),
        )
        again = await doorman.events.publish("order-shipped", payload, key=f"ship-{run}")
        expect("the same key publishes once", again, published)
        copies = [d async for d in doorman.deliveries.list(publication=published.id)]
        expect(
            "deliveries.list(publication=) holds the copy",
            [(d.kind, d.to, d.name, d.publication) for d in copies],
            [("event", name, "order-shipped", published.id)],
        )
        if copies:
            seen = await settled(doorman, copies[0].id, lambda d: d.status == "delivered")
            expect("the copy is delivered", seen.status, "delivered")
            arrived = receiver.of(copies[0].id)
            expect("the endpoint got it once", len(arrived), 1)
            if arrived:
                delivery = await doorman.deliveries.verify({"Authorization": arrived[0]["authorization"]}, arrived[0]["body"])
                expect(
                    "deliveries.verify reads the event as published",
                    (delivery.kind, delivery.sender, delivery.name, delivery.payload),
                    ("event", name, "order-shipped", payload),
                )
        expect(
            "subscribing to an event that does not exist is a 404",
            await refused(doorman.events.subscribe(f"nobody-{run}.x", endpoint="jobs")),
            404,
        )
        expect("publishing an event the definition does not list is a 422", await refused(doorman.events.publish(f"other-{run}")), 422)
        await doorman.events.unsubscribe([heard, heard])
        expect("events.unsubscribe", await doorman.events.subscriptions(), [])
        after = await doorman.events.publish("order-shipped")
        expect("and a publish then makes no copy", (after.copies, after.skipped), (0, 0))
        expect("a publish answer is a Published", isinstance(after, Published), True)


async def refused_type(call: object) -> type | None:
    try:
        await call
    except DoormanError as error:
        return type(error)
    return None


if __name__ == "__main__":
    asyncio.run(main())
