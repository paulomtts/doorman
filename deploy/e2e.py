"""End-to-end run against the local Compose stack, using the client package as an app would.

    uv run --project clients/python python deploy/e2e.py

It reads local secrets from .env, creates throwaway apps, people and containers, and never prints a secret. It stops
OpenFGA for one registration, and starts it again. Run it at most once a minute: the registration limit is per address.

When doorman is published on another host port, set DOORMAN_URL to its address (here and for sdk_e2e.py), and set
COMPOSE_FILE to compose.yaml and the override that moves the port, so a service started again keeps it.
"""

import asyncio
import base64
import hashlib
import html
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import httpx
from doorman_client import Doorman, DoormanError, Never, NoAccess, Take, Unauthenticated

KEYCLOAK = "http://localhost:8080"
REALM = f"{KEYCLOAK}/realms/doorman"
DOORMAN = os.environ.get("DOORMAN_URL", "http://localhost:8000")
MAILPIT = "http://localhost:8025"
CALLBACK = "http://localhost:9999/callback"
ENV = dict(line.split("=", 1) for line in (Path(__file__).parents[1] / ".env").read_text().splitlines() if "=" in line)
failures: list[str] = []


def expect(what: str, got: object, wanted: object) -> None:
    ok = got == wanted
    sys.stdout.write(f"{'ok  ' if ok else 'FAIL'} {what}" + ("" if ok else f": got {got!r}, wanted {wanted!r}") + "\n")
    if not ok:
        failures.append(what)


def token(data: dict, realm: str = REALM) -> str:
    response = httpx.post(f"{realm}/protocol/openid-connect/token", data=data)
    response.raise_for_status()
    return response.json()["access_token"]


def claims(access_token: str) -> dict:
    body = access_token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


def sign_in(client_id: str, secret: str, email: str, password: str, callback: str = CALLBACK) -> str:
    return sign_in_tokens(client_id, secret, email, password, callback)["access_token"]


def sign_in_tokens(client_id: str, secret: str, email: str, password: str, callback: str = CALLBACK) -> dict:
    """Authorization code with PKCE, filling in Keycloak's login form as a browser would. Keycloak refuses a person who is
    not a member of the app with a page (403), and no code."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = {
        "client_id": client_id,
        "redirect_uri": callback,
        "response_type": "code",
        "scope": "openid",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    with httpx.Client() as browser:
        page = browser.get(f"{REALM}/protocol/openid-connect/auth", params=params)
        action = html.unescape(re.search(r'action="([^"]+)"', page.text).group(1))
        cookies = "; ".join(f"{cookie.name}={cookie.value}" for cookie in browser.cookies.jar)
        answer = browser.post(action, data={"username": email, "password": password}, headers={"Cookie": cookies})
    location = answer.headers.get("location", "")
    if not location.startswith(callback):
        raise RuntimeError(f"sign-in did not return to the app: {answer.status_code}")
    code = parse_qs(urlsplit(location).query)["code"][0]
    form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "client_secret": secret,
        "code": code,
        "redirect_uri": callback,
        "code_verifier": verifier,
    }
    response = httpx.post(f"{REALM}/protocol/openid-connect/token", data=form)
    response.raise_for_status()
    return response.json()


def admin_headers() -> dict:
    """Keycloak's own administrator, used only to set the scene and to look at what really happened."""
    form = {"grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": ENV["KEYCLOAK_ADMIN_PASSWORD"]}
    return {"Authorization": f"Bearer {token(form, f'{KEYCLOAK}/realms/master')}"}


def client_enabled(name: str) -> bool:
    clients = httpx.get(f"{KEYCLOAK}/admin/realms/doorman/clients", params={"clientId": name}, headers=admin_headers())
    return clients.json()[0]["enabled"]


def remove_by_hand(app: "App", user: str, role: str) -> None:
    """What an administrator might do in Keycloak's console, behind doorman's back."""
    headers, base = admin_headers(), f"{KEYCLOAK}/admin/realms/doorman"
    client = httpx.get(f"{base}/clients", params={"clientId": app.name}, headers=headers).json()[0]["id"]
    found = httpx.get(f"{base}/clients/{client}/roles/{role}", headers=headers).json()
    mapping = [{"id": found["id"], "name": role}]
    httpx.request("DELETE", f"{base}/users/{user}/role-mappings/clients/{client}", json=mapping, headers=headers).raise_for_status()


REGISTRATIONS_A_MINUTE = 10
"""What doorman allows `POST /apps` from one address, in windows that start on the minute."""
registered: list[int] = []
"""The minute of each `POST /apps` this run made."""


def registering() -> None:
    """Called before each `POST /apps`: once this run has made 10 in the current minute, or the minute is about to
    turn, it waits for the next minute, so the limit is never reached however fast the run goes."""
    if time.time() % 60 > 59 or registered.count(int(time.time()) // 60) >= REGISTRATIONS_A_MINUTE:
        time.sleep(60 - time.time() % 60 + 0.5)
    registered.append(int(time.time()) // 60)


def past_the_cut_off() -> None:
    """Tokens issued in the same second as a cut-off are refused, so wait for the next second."""
    time.sleep(1.1)


def can_sign_in(app: "App", secret: str) -> bool:
    try:
        App(app.name, secret).token()
        return True
    except httpx.HTTPStatusError:
        return False


class App:
    def __init__(self, name: str, secret: str):
        self.name, self.secret = name, secret

    def token(self) -> str:
        return token({"grant_type": "client_credentials", "client_id": self.name, "client_secret": self.secret})

    def call(self, method: str, path: str, service: str = "", **options: object) -> httpx.Response:
        headers = {"Authorization": f"Bearer {service or self.token()}"}
        return httpx.request(method, DOORMAN + path, headers=headers, timeout=60, **options)

    def client(self) -> Doorman:
        return Doorman(client_id=self.name, client_secret=self.secret, doorman_url=DOORMAN, realm_url=REALM, env_file=None)


async def status_of(call: object) -> object:
    """What a call answers, or the status of the `DoormanError` it raises."""
    try:
        return await call
    except DoormanError as error:
        return error.status


async def credits_hold(app: App, other: App, run: str) -> None:
    """On the real database: balances hold under calls at once, keep their amount across settings, and are each app's own."""
    credits, name = app.client().credits, f"e2e:{run}"
    await credits.create(name, capacity=50, refill=Never())
    takes = await asyncio.gather(*(status_of(credits.take(name)) for _ in range(200)))
    went = [(taken.ok, taken.left) if isinstance(taken, Take) else taken for taken in takes]
    expect(
        "200 takes at once from 50 credits: exactly 50 go through", sum(1 for one in went if isinstance(one, tuple) and one[0] is True), 50
    )
    expect("and every other is short, not an error", went.count((False, 0)), 150)
    expect("the balance reads 0", (await credits.read(name)).amount, 0)

    charged = f"{name}:charged"
    await credits.create(charged, capacity=10)
    await asyncio.gather(*(credits.charge(charged, 3) for _ in range(20)))
    expect("20 charges of 3 at once on 10 leave -50", (await credits.read(charged)).amount, -50)
    expect("and a take below zero is not ok", (await credits.take(charged)).ok, False)

    settings = f"{name}:settings"
    await credits.create(settings, capacity=10)
    await credits.take(settings, 2)
    await credits.create(settings, capacity=10)
    expect("creating again with the same settings leaves the amount", (await credits.read(settings)).amount, 8)
    await credits.create(settings, capacity=5)
    expect("a smaller capacity lowers the amount to it", (await credits.read(settings)).amount, 5)

    keyed = f"{name}:keyed"
    await credits.create(keyed, capacity=100)
    answers = await asyncio.gather(*(credits.take(keyed, 4, key=f"take-{run}") for _ in range(10)))
    expect("a take with a key sent 10 times at once takes once", (await credits.read(keyed)).amount, 96)
    expect("and every answer is the first one's", {(taken.ok, taken.left) for taken in answers}, {(True, 96)})
    await asyncio.gather(*(credits.charge(keyed, 6, key=f"charge-{run}") for _ in range(2)))
    expect("a charge with a key sent twice at once charges once", (await credits.read(keyed)).amount, 90)

    fresh = f"{name}:fresh"
    created = await asyncio.gather(*(status_of(credits.create(fresh, capacity=3)) for _ in range(10)))
    expect("10 creates of one new name at once all succeed", created, [None] * 10)
    expect("and make one balance", [balance.name for balance in await credits.list(prefix=fresh)], [fresh])

    await credits.create([f"{name}:Case:a", f"{name}:case:b"], capacity=1)
    expect("a prefix is matched with its case", [b.name for b in await credits.list(prefix=f"{name}:case:")], [f"{name}:case:b"])
    awkward, lookalike = f"{name}:50%_off/a b", f"{name}:50xyoff/a b"
    await credits.create([awkward, lookalike], capacity=2)
    expect("a name with %, _ and / is taken from", (await credits.take(awkward)).left, 1)
    matched = [balance.name for balance in await credits.list(prefix=f"{name}:50%_")]
    expect("and a prefix holding % and _ matches them as themselves", matched, [awkward])
    expect("and listing after it goes on past it", [b.name for b in await credits.list(prefix=f"{name}:50", after=awkward)], [lookalike])

    theirs = other.client().credits
    expect("another app cannot read the balance", await status_of(theirs.read(name)), 404)
    expect("nor take from it", await status_of(theirs.take(name)), 404)
    expect("deleting it there deletes nothing here", await status_of(theirs.delete(name)), None)
    expect("the first app's balance is unchanged", (await credits.read(name)).amount, 0)
    await theirs.create(name, capacity=7)
    expect("its own balance of the same name is separate", ((await theirs.read(name)).amount, (await credits.read(name)).amount), (7, 0))
    await theirs.delete(name)

    mine = [name, charged, settings, keyed, fresh, f"{name}:Case:a", f"{name}:case:b", awkward, lookalike]
    await credits.delete(mine)
    expect("the run's balances are deleted", (await credits.list(prefix=name), await status_of(credits.read(name))), ([], 404))


def asked_for(client_id: str, secret: str, scope: str | None) -> httpx.Response:
    """Keycloak's answer to a client-credentials request, with `scope` asked for when given."""
    form = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": secret} | ({"scope": scope} if scope else {})
    return httpx.post(f"{REALM}/protocol/openid-connect/token", data=form)


async def refused_by(app: App, token: str, body: str) -> bool:
    """Whether the app's `deliveries.verify` refuses a delivery carrying this token."""
    try:
        await app.client().deliveries.verify({"Authorization": f"Bearer {token}"}, body)
        return False
    except Unauthenticated:
        return True


def callback_scopes(name: str) -> list[str]:
    """The client scopes Keycloak holds for the app `name`, asked as its administrator."""
    scopes = httpx.get(f"{KEYCLOAK}/admin/realms/doorman/client-scopes", headers=admin_headers()).json()
    return [scope["name"] for scope in scopes if scope["name"] == f"callback-{name}"]


async def callback_tokens(app: App, other: App) -> None:
    """A token Keycloak issues to `doorman-callbacks` for one app's scope is accepted by that app alone, and by nobody
    else: not the other app, not doorman. No app can get one for itself."""
    secret = ENV["DOORMAN_CALLBACKS_SECRET"]
    issued = asked_for("doorman-callbacks", secret, f"callback-{app.name}")
    expect("doorman-callbacks gets a token for the app's callback scope", issued.status_code, 200)
    callback = issued.json()["access_token"]
    seen = claims(callback)
    expect("its audience is exactly the app", seen.get("aud"), app.name)
    expect("it is issued to doorman-callbacks as an access token", (seen.get("azp"), seen.get("typ")), ("doorman-callbacks", "Bearer"))
    expect("it lasts five minutes", seen["exp"] - seen["iat"], 300)
    expect("it carries no roles", (seen.get("resource_access"), seen.get("realm_access")), (None, None))
    body = json.dumps({"id": "d-e2e", "kind": "job", "sender": other.name, "name": "refund", "payload": {"n": 1}, "attempt": 1})
    delivery = await app.client().deliveries.verify({"Authorization": f"Bearer {callback}"}, body)
    expect("the app reads a delivery with it", (delivery.id, delivery.sender, delivery.payload), ("d-e2e", other.name, {"n": 1}))
    expect("the other app refuses it", await refused_by(other, callback, body), True)
    expect("doorman refuses it", httpx.get(f"{DOORMAN}/apps/self", headers={"Authorization": f"Bearer {callback}"}).status_code, 401)
    expect(
        "a token altered in its last character is refused",
        await refused_by(app, callback[:-1] + ("Q" if callback[-1] == "A" else "A"), body),
        True,
    )

    expect("the app's own token is refused", await refused_by(app, app.token(), body), True)
    for scope in (f"callback-{app.name}", f"callback-{other.name}"):
        answer = asked_for(app.name, app.secret, scope)
        refusal = (answer.status_code, answer.json().get("error"))
        expect(
            f"Keycloak refuses an app asking for {'its own' if app.name in scope else 'the other'} callback scope",
            refusal,
            (400, "invalid_scope"),
        )
    bare = asked_for("doorman-callbacks", secret, None).json()["access_token"]
    expect("doorman-callbacks' token without a scope names no audience", claims(bare).get("aud"), None)
    expect("and is refused", await refused_by(app, bare, body), True)
    both = asked_for("doorman-callbacks", secret, f"callback-{app.name} callback-{other.name}").json()["access_token"]
    expect("a token for two apps' scopes", sorted(claims(both).get("aud", [])), sorted([app.name, other.name]))
    expect("is refused by both", (await refused_by(app, both, body), await refused_by(other, both, body)), (True, True))


def compose(*args: str) -> None:
    subprocess.run(["docker", "compose", *args], capture_output=True, text=True, check=True, timeout=180)


def scope_events(since: int) -> list[tuple[str, str]]:
    """What Keycloak's admin events say was done to client scopes themselves since `since` (milliseconds): operation
    and path."""
    params = {"resourceTypes": "CLIENT_SCOPE", "max": 200}
    events = httpx.get(f"{KEYCLOAK}/admin/realms/doorman/admin-events", params=params, headers=admin_headers()).json()
    return [
        (event["operationType"], event["resourcePath"])
        for event in events
        if event["time"] >= since and event["resourcePath"].startswith("client-scopes/")
    ]


async def failed_registration_leaves_no_scope(registration_token: str, name: str) -> None:
    """With OpenFGA stopped, a registration fails after its client and callback scope are made: both are removed."""
    registering()
    since = int(time.time() * 1000) - 1000
    compose("stop", "openfga")
    try:
        headers = {"Authorization": f"Bearer {registration_token}"}
        failed = httpx.post(f"{DOORMAN}/apps", json=definition(name), headers=headers, timeout=60)
    finally:
        compose("up", "-d", "--wait", "--no-deps", "openfga")
    expect("a registration that fails once its callback scope is made answers 503", failed.status_code, 503)
    done = scope_events(since)
    made = [path for operation, path in done if operation == "CREATE"]
    expect("its callback scope had been made", len(made), 1)
    expect("and was deleted", [path for operation, path in done if operation == "DELETE"], made)
    expect("no callback scope of the name is left", callback_scopes(name), [])
    left = httpx.get(f"{KEYCLOAK}/admin/realms/doorman/clients", params={"clientId": name}, headers=admin_headers()).json()
    expect("nor its client", left, [])


def allowed_page(app: App, user: str, permission: str, service: str = "", **page: object) -> httpx.Response:
    body = {"user_id": user, "permission": permission, "resource_type": "invoice", **page}
    return app.call("POST", "/check/list", service, json=body)


def every_listed(app: App, user: str, permission: str, limit: int) -> list[str]:
    """Every page, from the first until one names no next, on one token."""
    service, found, after = app.token(), [], None
    while True:
        page = allowed_page(app, user, permission, service, after=after, limit=limit).json()
        found += page["resource_ids"]
        after = page["next"]
        if after is None:
            return found


async def checked(client: Doorman, user: str, permission: str, items: list[str]) -> list[str]:
    return [item for item in items if await client.items.can(user, permission, item)]


def definition(name: str, roles: dict | None = None) -> dict:
    return {
        "name": name,
        "redirect_uris": [CALLBACK],
        "home_url": "http://localhost:9999/",
        "resource_types": {"invoice": ["view", "edit"]},
        "roles": {"viewer": ["invoice:view"], "editor": ["invoice:view", "invoice:edit"]} if roles is None else roles,
        "branding": None,
        "endpoints": {},
        "accepts": {},
        "publishes": {},
    }


def brand_attributes(app: "App") -> dict:
    """What doorman's login theme reads from the app's client."""
    found = httpx.get(f"{KEYCLOAK}/admin/realms/doorman/clients", params={"clientId": app.name}, headers=admin_headers()).json()[0]
    return {key: value for key, value in found.get("attributes", {}).items() if key.startswith("doorman.brand.")}


def is_json(line: str) -> bool:
    try:
        json.loads(line)
        return True
    except ValueError:
        return False


LOCK_PROBE = """
import os, threading, time
from app.kernel.errors import Unavailable
from app.platform.sql.locks import MOST_IN_LINE, DbLocks

locks, elsewhere = DbLocks(os.environ["DATABASE_URL"]), DbLocks(os.environ["DATABASE_URL"])
got = {}

def take(holder, key, name):
    try:
        with holder.hold(key):
            got[name] = time.monotonic()
    except Unavailable:
        got[name] = None

def start(*args):
    thread = threading.Thread(target=take, args=args)
    thread.start()
    return thread

with locks.hold("probe"):
    waiter, other = start(elsewhere, "probe", "same"), start(elsewhere, "unrelated", "other")
    other.join(5)
    time.sleep(1)
    waited, other_waited = "same" not in got, "other" not in got
    line = [start(locks, "probe", f"line{n}") for n in range(MOST_IN_LINE + 1)]
    time.sleep(2)
    refused = any(got.get(f"line{n}", 0) is None for n in range(MOST_IN_LINE + 1))
for thread in (waiter, *line):
    thread.join(30)
with locks.hold("probe"):
    again = True
print(f"waited={waited} other={other_waited} refused={refused} again={again}")
"""

SETTINGS_PROBE = """
from app.bootstrap.settings import Settings

names = ("DATABASE_URL", "KEYCLOAK_URL", "KEYCLOAK_PUBLIC_URL", "KEYCLOAK_CLIENT_SECRET", "OPENFGA_URL", "OPENFGA_KEY")
print(Settings.from_env({name: "x" for name in names}).allow_local_redirects)
"""


def inside_doorman(script: str) -> str:
    """Runs Python in the service's own container, for what only shows against the real database and settings."""
    command = ["docker", "compose", "exec", "-T", "doorman", "/srv/.venv/bin/python", "-c", script]
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=90).stdout.strip()


RECEIVER = """
import base64, json, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

ANSWERS = {"/ok": (0, 204), "/slow": (2, 204), "/hang": (30, 204), "/fail": (0, 500)}
records, lock, state = [], threading.Lock(), {"open": 0}


class Receiver(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        path = urlsplit(self.path).path
        with lock:
            state["open"] += 1
            records.append({"at": time.time(), "path": path, "authorization": self.headers.get("Authorization"),
                            "body": base64.b64encode(body).decode(), "open": state["open"]})
        wait, status = ANSWERS.get(path, (0, 404))
        try:
            time.sleep(wait)
            self.send_response(status)
            self.send_header("Content-Length", "0")
            self.end_headers()
        finally:
            with lock:
                state["open"] -= 1

    def do_GET(self):
        if self.path == "/quit":
            threading.Thread(target=server.shutdown).start()
        with lock:
            report = json.dumps(records).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(report)))
        self.end_headers()
        self.wfile.write(report)


server = ThreadingHTTPServer(("0.0.0.0", 9200), Receiver)
server.daemon_threads = True
ending = threading.Timer(900, server.shutdown)
ending.daemon = True
ending.start()
try:
    server.serve_forever()
finally:
    server.server_close()
"""
RECEIVED = "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:9200{path}', timeout=10).read().decode())"


class Receiver:
    """A webhook receiver inside doorman's container, on port 9200, which the dispatchers reach as `doorman:9200`:
    `/ok` answers 204, `/slow` the same after 2 seconds, `/hang` after 30, `/fail` 500. It records each request's
    time, `Authorization`, body and how many were open at once; what it recorded is read through a second `exec`, and
    never printed."""

    def __enter__(self) -> "Receiver":
        inside_doorman(RECEIVED.format(path="/quit"))
        command = ["docker", "compose", "exec", "-T", "doorman", "/srv/.venv/bin/python", "-c", RECEIVER]
        self.process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(40):
            time.sleep(0.25)
            if inside_doorman(RECEIVED.format(path="/report")).startswith("["):
                return self
        raise RuntimeError("the receiver did not start")

    def __exit__(self, *exc: object) -> None:
        inside_doorman(RECEIVED.format(path="/quit"))
        try:
            self.process.wait(10)
        except subprocess.TimeoutExpired:
            self.process.kill()

    def records(self) -> list[dict]:
        """Each request received: `at`, `path`, `authorization`, `body` (bytes), `id`, `attempt` and `open`."""
        found = json.loads(inside_doorman(RECEIVED.format(path="/report")) or "[]")
        for record in found:
            record["body"] = base64.b64decode(record["body"])
            sent = json.loads(record["body"]) if record["body"] else {}
            record["id"], record["attempt"] = sent.get("id"), sent.get("attempt")
        return found

    def of(self, id: str) -> list[dict]:
        return [record for record in self.records() if record["id"] == id]

    def wait_for(self, id: str, count: int = 1, seconds: float = 30, every: float = 0.5) -> list[dict]:
        """The requests carrying the delivery `id`, once there are `count` of them or `seconds` have passed."""
        deadline, found = time.monotonic() + seconds, []
        while time.monotonic() < deadline:
            found = self.of(id)
            if len(found) >= count:
                break
            time.sleep(every)
        return found


CALLBACK_PROBE = """
import json, socket
from app.bootstrap.settings import DispatcherSettings
from app.modules.relay.adapters.http_callbacks import HttpCallbacks
from app.platform.callbacks import Webhooks, webhook_client

posted = []

class Recording(Webhooks):
    def post(self, url, address, token, body):
        posted.append(url)
        return 204

webhooks = Recording(webhook_client(), allow_local=False)
callbacks = HttpCallbacks(webhooks)
names = ("localhost", "127.0.0.1.nip.io", socket.gethostname(), "example.com")
settings = DispatcherSettings.from_env({"DATABASE_URL": "x", "KEYCLOAK_URL": "x", "KEYCLOAK_CALLBACKS_SECRET": "x"})
print(json.dumps({
    "answers": [callbacks.post(f"https://{name}/x", "token", b"{}") for name in names],
    "posted": posted,
    "loopback": sorted(webhooks.resolve("127.0.0.1.nip.io", 443)),
    "local": settings.allow_local_callbacks,
}))
"""


def deliveries_of(app: App, ids: list[str], held: str) -> dict[str, dict]:
    """The sender's view of its deliveries, by ID."""
    answer = app.call("POST", "/deliveries/read", held, json={"ids": ids})
    if answer.status_code != 200:
        raise RuntimeError(f"reading deliveries answered {answer.status_code}")
    return {delivery["id"]: delivery for delivery in answer.json()["deliveries"]}


def leased_until(id: str) -> int | None:
    """The end of the lease of delivery `id` while it is `delivering` on attempt 1, read from the database; None
    otherwise."""
    query = f"SELECT lease_until FROM deliveries WHERE id = '{id}' AND status = 'delivering' AND attempts = 1"
    command = ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "keycloak", "-d", "doorman", "-Atc", query]
    found = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60).stdout.strip()
    return int(found) if found.isdigit() else None


def state_in_database(id: str) -> tuple[str, int] | None:
    """The status and attempts of delivery `id`, read from the database; None when it cannot be read."""
    query = f"SELECT status || '|' || attempts FROM deliveries WHERE id = '{id}'"
    command = ["docker", "compose", "exec", "-T", "postgres", "psql", "-U", "keycloak", "-d", "doorman", "-Atc", query]
    found = subprocess.run(command, capture_output=True, text=True, check=False, timeout=60).stdout.strip()
    status, _, attempts = found.partition("|")
    return (status, int(attempts)) if attempts.isdigit() else None


def until(check: object, seconds: float, every: float = 0.5) -> object:
    """Asks `check` until it answers something true, or `seconds` have passed; its last answer."""
    deadline, answer = time.monotonic() + seconds, None
    while time.monotonic() < deadline:
        answer = check()
        if answer:
            return answer
        time.sleep(every)
    return answer


def running_dispatchers() -> int:
    listed = subprocess.run(
        ["docker", "compose", "ps", "-q", "--status", "running", "dispatcher"], capture_output=True, text=True, check=True, timeout=60
    )
    return len(listed.stdout.split())


async def jobs_are_delivered(app: App, other: App, run: str, started: str) -> None:
    """The dispatchers deliver, live: an app's job to itself arrives as sent and passes `deliveries.verify`; two
    dispatchers never hold more than 4 of one receiver's deliveries at once and deliver each once; a failed job waits
    for its retry and can be cancelled; one past its `max_wait` expires; a dispatcher killed mid-attempt leaves the
    delivery to its lease, and it is tried again once the lease runs out. Nothing sent, and no token, is logged.

    The kill is timed from the claim, as the lease is: the lease ends 60 seconds after the claim began (its
    `lease_until`, read from the database), and the delivery must read `delivering` on attempt 1 in every answer that
    came back up to 57 seconds after the claim: the sender's reads every 3 seconds, and the database's own every
    second, at least one of them in the last 10 of those seconds. An answer is timed when it came back. Measured on a
    host whose disk stalled for up to about 20 seconds at a time: the claim's commit to the receiver's arrival 0.002 to
    0.007 seconds; the claim's start, as the lease counts it (whole seconds), to the arrival 0.10 to 1.10 seconds; a
    sender's read, which also writes its rate-limit count, asked within the 57 seconds came back 20 seconds later,
    after attempt 2 had been taken, and in another run no sender's read came back in the last 12 seconds. A lease
    shorter than about 45 seconds, or a retry, reads `pending` or attempt 2 in those last 10 seconds, and fails."""
    marker = f"q-{run}"
    before = app.call("GET", "/apps/self").json()
    endpoints = {
        "ok": {"url": f"http://doorman:9200/ok?marker={marker}"},
        **{path: {"url": f"http://doorman:9200/{path}"} for path in ("slow", "hang", "fail")},
    }
    accepts = {name: {"endpoint": name} for name in endpoints}
    expect(
        "an app declares where its jobs arrive",
        app.call("PUT", "/apps/self", json=before | {"endpoints": endpoints, "accepts": accepts}).status_code,
        204,
    )
    kept = {"at": 0.0, "token": ""}

    def held() -> str:
        """The app's token, fetched again every two minutes: it lasts five."""
        if time.monotonic() - kept["at"] > 120:
            kept.update(at=time.monotonic(), token=app.token())
        return kept["token"]

    def send(name: str, payload: object = None, **more: object) -> str:
        answer = app.call("POST", "/jobs", held(), json={"to": app.name, "name": name, "payload": payload, **more})
        return answer.json()["ids"][app.name]

    tokens: list[str] = []
    payload = {"text": "ação ✓"}
    with Receiver() as receiver:
        expiring, expiring_sent, expiry = send("fail", None, max_wait=1), time.monotonic(), []

        def watch_expiry() -> None:
            while time.monotonic() < expiring_sent + 60 and not expiry:
                if deliveries_of(app, [expiring], held())[expiring]["status"] == "expired":
                    expiry.append(time.monotonic() - expiring_sent)
                time.sleep(1)

        watcher = threading.Thread(target=watch_expiry, daemon=True)
        watcher.start()
        first = send("ok", payload)
        done = until(lambda: deliveries_of(app, [first], held())[first]["status"] == "delivered", 30)
        seen = deliveries_of(app, [first], held())[first]
        expect(
            "an app's job to itself is delivered once, answered 204",
            (done, seen["status"], seen["attempts"], seen["http_status"]),
            (True, "delivered", 1, 204),
        )
        arrived = receiver.of(first)
        expect("the receiver got it once", len(arrived), 1)
        if arrived:
            tokens.append(arrived[0]["authorization"].removeprefix("Bearer "))
            delivery = await app.client().deliveries.verify({"Authorization": arrived[0]["authorization"]}, arrived[0]["body"])
            expect(
                "its headers and body pass deliveries.verify, the payload as sent",
                (delivery.id, delivery.kind, delivery.sender, delivery.name, delivery.payload, delivery.attempt),
                (first, "job", app.name, "ok", payload, 1),
            )
            expect("the payload's letters arrive unescaped", "ação ✓".encode() in arrived[0]["body"], True)

        expect("two dispatchers are running", running_dispatchers(), 2)
        slow = [send("slow", {"n": number}) for number in range(40)]
        started_slow = time.monotonic()
        until(lambda: {record["id"] for record in receiver.records() if record["path"] == "/slow"} >= set(slow), 120, 1)
        took = time.monotonic() - started_slow
        finished = until(lambda: {d["status"] for d in deliveries_of(app, slow, held()).values()} == {"delivered"}, 30, 5)
        expect("40 jobs to a slow receiver are all delivered", bool(finished), True)
        records = receiver.records()
        received = [record["id"] for record in records if record["path"] == "/slow"]
        expect("each was received exactly once", sorted(received), sorted(slow))
        most = max((record["open"] for record in records if record["path"] == "/slow"), default=0)
        expect("never more than 4 were open at once", most <= 4, True)
        sys.stdout.write(f"     (40 slow jobs took {took:.1f} s; at most {most} open at once)\n")

        failing = send("fail")
        tried = until(
            lambda: (lambda d: d["status"] == "pending" and d["attempts"] == 1)(deliveries_of(app, [failing], held())[failing]), 20, 0.25
        )
        seen = deliveries_of(app, [failing], held())[failing]
        expect(
            "a job answered 500 waits for its retry after 1 attempt",
            (bool(tried), seen["status"], seen["attempts"], seen["http_status"]),
            (True, "pending", 1, 500),
        )
        cancelled = app.call("POST", "/deliveries/cancel", held(), json={"ids": [failing]}).json()["cancelled"]
        again = app.call("POST", "/deliveries/cancel", held(), json={"ids": [failing]}).json()["cancelled"]
        expect("cancel returns its ID, and a second cancel nothing", (cancelled, again), ([failing], []))
        time.sleep(15)
        seen = deliveries_of(app, [failing], held())[failing]
        expect("and it is not tried again", (seen["status"], seen["attempts"], len(receiver.of(failing))), ("cancelled", 1, 1))
        written = until(lambda: in_loki(f'{{app="{app.name}"}} |= "{failing}"'), 75, 2) or []
        shown = [json.loads(line) for stream in written for _, line in stream["values"] if is_json(line)]
        expect(
            "the cancel's line is written by a dispatcher afterwards, once",
            [(line.get("id"), line.get("status")) for line in shown],
            [(failing, "cancelled")],
        )

        watcher.join(max(0.0, expiring_sent + 61 - time.monotonic()))
        expect("a failing job with max_wait=1 is expired within 45 seconds", bool(expiry) and expiry[0] <= 45, True)
        sys.stdout.write(f"     (read expired {expiry[0] if expiry else -1:.1f} s after it was sent)\n")

        large = app.call("POST", "/jobs", held(), json={"to": app.name, "name": "ok", "payload": "a" * 65_535})
        expect("a payload of 65,537 bytes is refused", large.status_code, 413)
        nobody = app.call("POST", "/jobs", held(), json={"to": f"nobody-{run}", "name": "ok"})
        refused = app.call("POST", "/jobs", held(), json={"to": other.name, "name": "ok"})
        expect(
            "a send to no such app, and one to an app that does not accept the name, read the same 404",
            ((nobody.status_code, nobody.json()), refused.status_code),
            ((404, refused.json()), 404),
        )

        hanging = send("hang")
        hung = receiver.wait_for(hanging, 1, 30, 0.25)
        expect("a job to a receiver that hangs reaches it", len(hung), 1)
        compose("kill", "dispatcher")
        killed = time.time()
        expect("both dispatchers are killed", until(lambda: running_dispatchers() == 0, 30), True)
        compose("up", "-d", "dispatcher")
        expect("the dispatchers are back", until(lambda: running_dispatchers() == 2, 30), True)
        if hung:
            lease_until = leased_until(hanging)
            expect(
                "attempt 1 reached the receiver within 2 seconds of its claim",
                lease_until is not None and hung[0]["at"] - (lease_until - 60) <= 2,
                True,
            )
            deadline = (lease_until or 0) - 3
            answered: list[tuple[float, tuple[str, int] | None]] = []

            def from_the_database() -> None:
                while time.time() < deadline:
                    answered.append((time.time(), state_in_database(hanging)))
                    time.sleep(1)

            reader = threading.Thread(target=from_the_database, daemon=True)
            reader.start()
            while time.time() < deadline:
                seen = deliveries_of(app, [hanging], held())[hanging]
                answered.append((time.time(), (seen["status"], seen["attempts"])))
                time.sleep(3)
            reader.join(60)
            answered = [(came, state) for came, state in answered if came < deadline]
            expect(
                "the killed attempt's delivery reads delivering until its lease runs out",
                ({state for _, state in answered}, any(came >= deadline - 10 for came, _ in answered)),
                ({("delivering", 1)}, True),
            )
            second = receiver.wait_for(hanging, 2, max(0.0, killed + 75 - time.time()), 1)
            gap = second[1]["at"] - second[0]["at"] if len(second) > 1 else None
            expect("within 75 seconds of the kill it arrives again, as attempt 2", [record["attempt"] for record in second], [1, 2])
            expect(
                "and that is the lease running out, not a retry: 50 seconds or more after attempt 1", gap is not None and gap >= 50, True
            )
            arrival = second[1]["at"] - killed if len(second) > 1 else None
            sys.stdout.write(f"     (attempt 2 came {gap or 0:.1f} s after attempt 1, {arrival or 0:.1f} s after the kill)\n")
        tokens += [record["authorization"].removeprefix("Bearer ") for record in receiver.records() if record["authorization"]]
    expect("the app's definition is put back", app.call("PUT", "/apps/self", json=before).status_code, 204)

    probe = json.loads(inside_doorman(CALLBACK_PROBE) or "{}")
    expect(
        "without local callbacks, a callback to localhost, a name resolving to 127.0.0.1, or the container itself is refused unsent",
        (probe.get("answers"), probe.get("posted")),
        ([None, None, None, 204], ["https://example.com/x"]),
    )
    expect("that name does resolve to 127.0.0.1", probe.get("loopback"), ["127.0.0.1"])
    expect("the dispatcher's settings leave local callbacks off unless asked for", probe.get("local"), False)

    logged = subprocess.run(
        ["docker", "compose", "logs", "dispatcher", "--no-log-prefix", "--since", started], capture_output=True, text=True, check=True
    ).stdout
    expect("every dispatcher log line is JSON", [line for line in logged.splitlines() if line and not is_json(line)][:3] == [], True)
    expect("the dispatchers say they ran", "The dispatcher is running." in logged, True)
    forms = ("ação", json.dumps("ação").strip('"'), marker, "9200")
    expect("no payload, endpoint or query is in the dispatchers' logs", [form in logged for form in forms], [False] * len(forms))
    expect("no callback token is in the dispatchers' logs", any(token in logged for token in tokens if token), False)


async def sends_are_paid_for(app: App, run: str) -> None:
    """On the real database a send spends the sender's balance in the transaction that queues it: 20 sends at once
    against one credit queue exactly one; a balance that does not exist charges nothing; a cancelled job, and one that
    expires, each give their credit back once."""
    before = app.call("GET", "/apps/self").json()
    endpoints = {"paid": {"url": "http://doorman:9201/paid"}}
    expect(
        "an app declares an endpoint nothing answers",
        app.call("PUT", "/apps/self", json=before | {"endpoints": endpoints, "accepts": {"paid": {"endpoint": "paid"}}}).status_code,
        204,
    )
    credits, name, held = app.client().credits, f"sends:{run}", app.token()
    await credits.create(name, capacity=2, refill=Never())

    def send(spend: dict, max_wait: int = 600) -> httpx.Response:
        body = {"to": app.name, "name": "paid", "payload": {"n": 1}, "max_wait": max_wait, "spend": spend}
        return app.call("POST", "/jobs", held, json=body)

    def left() -> int:
        return app.call("POST", "/credits/read", held, json={"names": [name]}).json()["balances"][0]["amount"]

    first = send({name: 1})
    expect("a paid send is charged 1", (first.status_code, first.json().get("charged")), (200, {name: 1}))
    expect("and the balance reads 1", left(), 1)
    paid = first.json()["ids"][app.name]

    seen, reading = [], threading.Event()

    def watch() -> None:
        while not reading.is_set():
            seen.append(left())

    watcher = threading.Thread(target=watch, daemon=True)
    watcher.start()
    with ThreadPoolExecutor(20) as pool:
        answers = list(pool.map(lambda _: send({name: 1}), range(20)))
    reading.set()
    watcher.join(30)
    codes = sorted(answer.status_code for answer in answers)
    expect("20 paid sends at once on one credit: exactly one more is accepted, the rest 402", codes, [200] + [402] * 19)
    expect(
        "a balance that never refills gives no Retry-After", {a.headers.get("Retry-After") for a in answers if a.status_code == 402}, {None}
    )
    expect("the balance never reads below 0, and reads 0 after", (min([*seen, left()]), left()), (0, 0))
    other = next(answer.json()["ids"][app.name] for answer in answers if answer.status_code == 200)

    nowhere = send({f"nowhere:{run}": 1})
    expect(
        "a send naming a balance that does not exist is accepted, charged nothing",
        (nowhere.status_code, nowhere.json().get("charged")),
        (200, {}),
    )

    def waiting(id: str) -> bool:
        delivery = deliveries_of(app, [id], held)[id]
        return delivery["status"] == "pending" and delivery["attempts"] >= 1

    expect("the paid job fails its first attempt and waits for a retry", bool(until(lambda: waiting(paid), 30, 0.25)), True)
    cancelled = app.call("POST", "/deliveries/cancel", held, json={"ids": [paid]}).json()["cancelled"]
    expect("cancelling the paid job puts its credit back", (cancelled, left()), ([paid], 1))
    again = app.call("POST", "/deliveries/cancel", held, json={"ids": [paid]}).json()["cancelled"]
    expect("and cancelling it again does not", (again, left()), ([], 1))

    expiring = send({name: 1}, max_wait=1)
    expect("a paid job with max_wait=1 takes the credit", (expiring.status_code, left()), (200, 0))
    gone = expiring.json()["ids"][app.name]
    expired = until(lambda: deliveries_of(app, [gone], held)[gone]["status"] == "expired", 60, 1)
    expect("it fails its way to expired, and puts the credit back", (bool(expired), left()), (True, 1))

    app.call("POST", "/deliveries/cancel", held, json={"ids": [other, nowhere.json()["ids"][app.name]]})
    expect("the last paid job cancelled, the balance is full again", left(), 2)
    await credits.delete(name)
    expect("the app's definition is put back", app.call("PUT", "/apps/self", json=before).status_code, 204)


FILL = """
import os, sys, time
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])
now, (action, prefix, sender, receiver, event) = int(time.time()), sys.argv[1:]
with engine.begin() as connection:
    if action == "fill":
        rows = [
            {"id": f"{prefix}{n:04}", "sender": sender, "receiver": receiver, "name": event, "now": now,
              "far": now + 6 * 86400}
            for n in range(1000)
        ]
        connection.execute(
            text(
                "INSERT INTO deliveries (id, kind, sender, receiver, name, payload, status, attempts, accepted_at, expires_at,"
                " due_at, refunded) VALUES (:id, 'event', :sender, :receiver, :name, 'null', 'pending', 0, :now, :far, :far, false)"
            ),
            rows,
        )
    else:
        connection.execute(text("DELETE FROM deliveries WHERE id LIKE :prefix"), {"prefix": prefix + "%"})
    print(connection.execute(text("SELECT count(*) FROM deliveries WHERE id LIKE :prefix"), {"prefix": prefix + "%"}).scalar())
"""


def filled(action: str, prefix: str, sender: str, receiver: str, event: str) -> str:
    """Writes, or removes, 1,000 pending copies from `sender` to `receiver` straight into `deliveries`, due in six days,
    so the receiver's queue from the sender is full without changing the running code's cap; the rows left."""
    command = ["docker", "compose", "exec", "-T", "doorman", "/srv/.venv/bin/python", "-c", FILL, action, prefix, sender, receiver, event]
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=90).stdout.strip()


async def events_reach_subscribers(publisher: App, subscriber: App, third: App, run: str) -> None:
    """Events, live, between three apps: a subscriber gets the publisher's event and `verify` passes; only the
    publisher reads the copy; an app not listed, and an event that does not exist, read the same 404; a full queue skips
    its subscriber, says so in both apps' logs without the payload, and does not hold back another subscriber; a
    subscriber dropped from the publisher's list has its waiting copy cancelled."""
    event, marker = "order-shipped", f"ev-{run}"
    heard, own = f"{publisher.name}.{event}", {app.name: app.call("GET", "/apps/self").json() for app in (publisher, subscriber, third)}

    def define(app: App, **changes: object) -> int:
        return app.call("PUT", "/apps/self", json=own[app.name] | changes).status_code

    def publish(payload: object, name: str = event) -> httpx.Response:
        return publisher.call("POST", f"/events/{name}", json={"payload": payload})

    def subscribe(app: App, events: list[str], endpoint: str = "events") -> httpx.Response:
        return app.call("PUT", "/subscriptions", json={"events": events, "endpoint": endpoint})

    endpoints = {"events": {"url": f"http://doorman:9200/ok?marker={marker}"}, "failing": {"url": "http://doorman:9200/fail"}}
    expect("the publisher lists the subscriber for its event", define(publisher, publishes={event: [subscriber.name]}), 204)
    expect(
        "the subscriber and the third app declare endpoints",
        (define(subscriber, endpoints=endpoints), define(third, endpoints=endpoints)),
        (204, 204),
    )
    with Receiver() as receiver:
        expect("the subscriber subscribes", subscribe(subscriber, [heard]).status_code, 204)
        listed = subscriber.call("GET", "/subscriptions").json()
        expect("and reads its subscription back", listed, {"subscriptions": [{"event": heard, "endpoint": "events"}]})
        payload = {"text": "ação ✓", "run": run}
        first = publish(payload)
        answer = first.json()
        expect(
            "a publish answers one copy, none skipped, nothing charged",
            (first.status_code, answer.get("copies"), answer.get("skipped"), answer.get("charged")),
            (200, 1, 0, {}),
        )
        expect("and tells nothing about who", sorted(answer), ["charged", "copies", "id", "skipped"])
        publication = answer.get("id", "")
        copies = publisher.call("GET", "/deliveries", params={"publication": publication}).json()["deliveries"]
        expect(
            "deliveries.list(publication=) shows the copy to the publisher",
            [(c["kind"], c["to"], c["name"]) for c in copies],
            [("event", subscriber.name, event)],
        )
        copy = copies[0]["id"] if copies else ""
        arrived = receiver.wait_for(copy, 1, 30, 0.25)
        expect("the subscriber's endpoint receives it once", len(arrived), 1)
        if arrived:
            delivery = await subscriber.client().deliveries.verify({"Authorization": arrived[0]["authorization"]}, arrived[0]["body"])
            expect(
                "it is the event, from the publisher, and passes the subscriber's verify",
                (delivery.id, delivery.kind, delivery.sender, delivery.name, delivery.payload),
                (copy, "event", publisher.name, event, payload),
            )
        expect("the subscriber cannot read the copy", subscriber.call("GET", f"/deliveries/{copy}").status_code, 404)

        unlisted = subscribe(third, [heard])
        missing = subscribe(third, [f"{publisher.name}.no-such-event-{run}"])
        expect(
            "an app not listed, and an event that does not exist, read the same 404",
            ((unlisted.status_code, unlisted.json()), missing.status_code),
            ((404, missing.json()), 404),
        )
        expect("a publish of an event the definition does not list is 422", publish(None, f"not-declared-{run}").status_code, 422)

        prefix = f"fill-{run}-"
        expect(
            "1,000 copies wait for the subscriber from the publisher",
            filled("fill", prefix, publisher.name, subscriber.name, event),
            "1000",
        )
        try:
            secret = {"marker": f"skip-payload-{run}"}
            full = publish(secret)
            answer = full.json()
            expect(
                "a publish to a full queue is not refused: no copy, one skipped, nothing charged",
                (full.status_code, answer.get("copies"), answer.get("skipped"), answer.get("charged")),
                (200, 0, 1, {}),
            )
            skipped_in = answer.get("id", "")
            expect("a second subscriber is listed", define(publisher, publishes={event: [subscriber.name, third.name]}), 204)
            expect("and subscribes", subscribe(third, [heard]).status_code, 204)
            both = publish(secret).json()
            expect("it gets its copy while the full one is skipped", (both.get("copies"), both.get("skipped")), (1, 1))
            lines = {}
            for app in (publisher, subscriber):
                found = until(lambda app=app: in_loki(f'{{app="{app.name}"}} |= "{skipped_in}"'), 75, 2) or []
                lines[app.name] = [line for stream in found for _, line in stream["values"]]
            shown = [json.loads(line) for line in lines[publisher.name] + lines[subscriber.name] if is_json(line)]
            expect(
                "the skip is in the publisher's and the subscriber's logs",
                [(line.get("status"), line.get("reason"), line.get("subscriber")) for line in shown],
                [("skipped", "queue full", subscriber.name)] * 2,
            )
            expect(
                "and the payload is not", any(secret["marker"] in line for line in lines[publisher.name] + lines[subscriber.name]), False
            )
        finally:
            expect("the 1,000 written copies are removed", filled("clear", prefix, publisher.name, subscriber.name, event), "0")

        for app in (subscriber, third):
            expect("unsubscribe", app.call("POST", "/subscriptions/remove", json={"events": [heard]}).status_code, 204)
        after = publish(None).json()
        expect("after unsubscribing, a publish makes no copy and skips nobody", (after.get("copies"), after.get("skipped")), (0, 0))

        expect("the subscriber subscribes at a failing endpoint", subscribe(subscriber, [heard], "failing").status_code, 204)
        waiting = publish({"n": 2}).json().get("id", "")
        failing = publisher.call("GET", "/deliveries", params={"publication": waiting}).json()["deliveries"]
        failing_id = failing[0]["id"] if failing else ""

        def read_copy() -> dict:
            return publisher.call("GET", f"/deliveries/{failing_id}").json()

        tried = until(lambda: (lambda d: d.get("status") == "pending" and d.get("attempts") == 1)(read_copy()), 20, 0.25)
        expect("its copy waits for a retry after a 500", bool(tried), True)
        expect("the publisher drops the subscriber from its list", define(publisher, publishes={event: [third.name]}), 204)
        dropped = time.monotonic()
        gone = until(lambda: read_copy().get("status") == "cancelled", 45, 1)
        sys.stdout.write(f"     (the waiting copy read cancelled {time.monotonic() - dropped:.1f} s after the drop)\n")
        expect("within 45 seconds the waiting copy is cancelled", bool(gone), True)
        subscriber.call("POST", "/subscriptions/remove", json={"events": [heard]})
    for app in (publisher, subscriber, third):
        expect("the app's definition is put back", app.call("PUT", "/apps/self", json=own[app.name]).status_code, 204)


STATUS_PROBE = """
import os, sys
from sqlalchemy import create_engine, text

engine = create_engine(os.environ["DATABASE_URL"])
with engine.connect() as connection:
    found = connection.execute(text("SELECT status FROM deliveries WHERE id = ANY(:ids)"), {"ids": sys.argv[1:]}).scalars()
    print(" ".join(sorted(found)))
"""


def statuses_inside(ids: list[str]) -> list[str]:
    """The deliveries' statuses as the database holds them, read inside doorman's container: an app that is disabled
    cannot read its own."""
    command = ["docker", "compose", "exec", "-T", "doorman", "/srv/.venv/bin/python", "-c", STATUS_PROBE, *ids]
    return subprocess.run(command, capture_output=True, text=True, check=False, timeout=90).stdout.split()


async def the_features_meet(app: App, other: App, switch: object, run: str, person: tuple[str, str, str]) -> None:
    """Where pace, disable, secret renewal and the log lines meet the queue, live: a paced endpoint delivers one job
    for each credit and the rest wait with no attempt; a renewed secret cancels nothing already accepted; a disabled
    sender's waiting jobs are cancelled and give their credits back; a disabled receiver's job waits, and is
    delivered once it is enabled; a delivery's final status is one line in each app's log, without its payload; and
    signing in and checking a permission answer as before while 200 jobs wait. `person` is someone in `app`: user ID,
    e-mail and password."""
    before = {one.name: one.call("GET", "/apps/self").json() for one in (app, other)}
    pace, spent, marker = f"hooks:{run}", f"spent:{run}", f"meet-payload-{run}"
    endpoints = {
        "paced": {"url": "http://doorman:9200/ok", "pace": pace},
        "fail": {"url": "http://doorman:9200/fail"},
        "slow": {"url": "http://doorman:9200/slow"},
    }
    mine = {"endpoints": endpoints, "accepts": {name: {"endpoint": name} for name in endpoints}}
    expect("the app declares a paced endpoint", app.call("PUT", "/apps/self", json=before[app.name] | mine).status_code, 204)
    theirs = {"endpoints": {"ok": {"url": "http://doorman:9200/ok"}}, "accepts": {"ok": {"endpoint": "ok", "from_apps": [app.name]}}}
    expect("the other app takes a job from it", other.call("PUT", "/apps/self", json=before[other.name] | theirs).status_code, 204)
    kept = {"at": 0.0, "token": ""}

    def held() -> str:
        """The app's token, fetched again every two minutes, and at once after `kept["at"]` is cleared."""
        if time.monotonic() - kept["at"] > 120:
            kept.update(at=time.monotonic(), token=app.token())
        return kept["token"]

    def send(name: str, to: str = "", **more: object) -> str:
        body = {"to": to or app.name, "name": name, "payload": {"marker": marker}, **more}
        return app.call("POST", "/jobs", held(), json=body).json()["ids"][to or app.name]

    def read(*ids: str) -> list[tuple[str, int]]:
        seen = deliveries_of(app, list(ids), held())
        return [(seen[id]["status"], seen[id]["attempts"]) for id in ids]

    with Receiver() as receiver:
        credits = app.client().credits
        await credits.create(pace, capacity=1, refill=Never())
        paced = [send("paced"), send("paced")]
        one = until(lambda: ("delivered", 1) in read(*paced), 30)
        time.sleep(5)
        expect(
            "a paced endpoint with a balance of 1: one job is delivered, the other waits with no attempt",
            (bool(one), sorted(read(*paced))),
            (True, [("delivered", 1), ("pending", 0)]),
        )
        waiting = next((id for id in paced if read(id) == [("pending", 0)]), paced[1])
        expect(
            "and the receiver got only the one",
            (len(receiver.of(waiting)), len(receiver.of(next(i for i in paced if i != waiting)))),
            (0, 1),
        )
        await credits.give(pace, 1)
        given = time.monotonic()
        delivered = until(lambda: read(waiting) == [("delivered", 1)], 75, 1)
        sys.stdout.write(f"     (the waiting paced job was delivered {time.monotonic() - given:.1f} s after the credit was given)\n")
        expect(
            "given a credit, the waiting one is delivered, and spends it", (bool(delivered), (await credits.read(pace)).amount), (True, 0)
        )

        failing = [send("fail"), send("fail")]
        tried = until(lambda: all(status == "pending" and attempts >= 1 for status, attempts in read(*failing)), 30)
        expect("two jobs to a failing endpoint wait for their retries", bool(tried), True)
        old, client = held(), app.client()
        time.sleep(1 - time.time() % 1 + 0.05)
        at_renewal = [attempts for _, attempts in read(*failing)]
        app.secret = switch(app, "secret").json()["client_secret"]
        client.use_secret(app.secret)
        sent = await status_of(client.jobs.send(other.name, "ok", {"marker": marker}))
        past_the_cut_off()
        kept["at"] = 0.0
        expect(
            "after a secret renewal the SDK's send, on a token it fetches anew, is accepted",
            read(sent.id)[0][0] in ("pending", "delivering", "delivered") if hasattr(sent, "id") else sent,
            True,
        )
        expect(
            "a send on a token from before the renewal is refused",
            app.call("POST", "/jobs", old, json={"to": app.name, "name": "fail"}).status_code,
            401,
        )
        rose = until(
            lambda: all(
                status == "pending" and attempts > then for (status, attempts), then in zip(read(*failing), at_renewal, strict=True)
            ),
            45,
            1,
        )
        sys.stdout.write(f"     (attempts at the renewal {at_renewal}, after it {[attempts for _, attempts in read(*failing)]})\n")
        expect("the renewal cancels nothing: the waiting jobs are tried again", bool(rose), True)
        app.call("POST", "/deliveries/cancel", held(), json={"ids": failing})

        credits = client.credits
        await credits.create(spent, capacity=5, refill=Never())
        paid = [send("fail", spend={spent: 1}), send("fail", spend={spent: 1})]
        expect("two paid jobs take 2 credits of 5", (await credits.read(spent)).amount, 3)
        old = held()
        expect("disable the sender", switch(app, "disable").status_code, 200)
        expect(
            "a disabled sender's send is refused", app.call("POST", "/jobs", old, json={"to": app.name, "name": "fail"}).status_code, 401
        )
        disabled = time.monotonic()
        gone = until(lambda: statuses_inside(paid) == ["cancelled", "cancelled"], 45, 1)
        sys.stdout.write(f"     (the disabled sender's jobs were cancelled {time.monotonic() - disabled:.1f} s after the disable)\n")
        expect("enable the sender again", switch(app, "enable").status_code, 200)
        past_the_cut_off()
        kept["at"] = 0.0
        expect(
            "within 45 seconds its waiting jobs are cancelled, as it reads once enabled",
            (bool(gone), [status for status, _ in read(*paid)]),
            (True, ["cancelled", "cancelled"]),
        )
        expect("and their credits are back", (await app.client().credits.read(spent)).amount, 5)

        expect("disable the receiver", switch(other, "disable").status_code, 200)
        meeting = send("ok", other.name)
        time.sleep(8)
        expect("a job sent to a disabled receiver waits with no attempt", read(meeting), [("pending", 0)])
        expect("enable the receiver", switch(other, "enable").status_code, 200)
        expect("once it is enabled, the job is delivered", bool(until(lambda: read(meeting) == [("delivered", 1)], 30, 1)), True)

        lines = {}
        for one in (app, other):
            found = until(lambda one=one: in_loki(f'{{app="{one.name}"}} |= "{meeting}"'), 30, 2) or []
            lines[one.name] = [json.loads(line) for stream in found for _, line in stream["values"] if is_json(line)]
        expect(
            "the sender's and the receiver's logs each hold one line for the delivery, delivered",
            {name: [(line.get("id"), line.get("status")) for line in found] for name, found in lines.items()},
            {one.name: [(meeting, "delivered")] for one in (app, other)},
        )
        expect(
            "no line in either log holds the payload", [in_loki(f'{{app="{one.name}"}} |= "{marker}"') for one in (app, other)], [[], []]
        )

        user, email, password = person
        account = f"{KEYCLOAK}/admin/realms/doorman/users/{user}"
        httpx.put(account, json={"enabled": True}, headers=admin_headers()).raise_for_status()
        try:
            checks = app.client().items

            async def answers() -> tuple[tuple[bool, bool], float]:
                began = time.monotonic()
                signed = bool(sign_in(app.name, app.secret, email, password))
                return (signed, await checks.can(user, "invoice:view", "456")), time.monotonic() - began

            for _ in range(15):
                usual, took = await answers()
                if usual == (True, True):
                    break
                await asyncio.sleep(3)
            expect("the person signs in and holds the permission", usual, (True, True))
            held_up = [send("slow") for _ in range(200)]
            busy, busy_took = await answers()
            queued = [status for status, _ in read(*held_up[-100:])]
            expect(
                "while 200 jobs wait for a slow endpoint, signing in and checking a permission answer as before",
                (busy, queued.count("pending") > 50),
                (usual, True),
            )
            expect("and as fast: under 5 seconds", busy_took < 5, True)
            sys.stdout.write(f"     (sign-in and check took {took:.2f} s before and {busy_took:.2f} s with 200 jobs waiting)\n")
            for page in (held_up[:100], held_up[100:]):
                app.call("POST", "/deliveries/cancel", held(), json={"ids": page})
        finally:
            httpx.put(account, json={"enabled": False}, headers=admin_headers()).raise_for_status()
        await app.client().credits.delete([pace, spent])
    for one in (app, other):
        expect("the app's definition is put back", one.call("PUT", "/apps/self", json=before[one.name]).status_code, 204)


def containers_reach_the_logs(run: str) -> None:
    """A labelled container outside this project shows in Loki; one without the label does not."""
    names = {f"e2e-labelled-{run}": ["--label", "doorman.logs=true"], f"e2e-unlabelled-{run}": []}
    try:
        for name, label in names.items():
            script = f"while true; do echo {name}; sleep 3; done"
            subprocess.run(
                ["docker", "run", "-d", "--rm", "--name", name, *label, "alpine", "sh", "-c", script], check=True, capture_output=True
            )
        query = (
            "import json,time,urllib.request,urllib.parse\n"
            f"q=urllib.parse.urlencode({{'query':'{{container=~\"e2e-.*{run}\"}}','start':str(int((time.time()-600)*1e9))}})\n"
            "found=json.load(urllib.request.urlopen('http://loki:3100/loki/api/v1/query_range?'+q))['data']['result']\n"
            "print(' '.join(sorted({s['stream']['container'] for s in found})))\n"
        )
        found = ""
        for _ in range(30):
            time.sleep(4)
            ask = ["docker", "compose", "exec", "-T", "doorman", "/srv/.venv/bin/python", "-c", query]
            found = subprocess.run(ask, capture_output=True, text=True, check=True).stdout.strip()
            if found:
                break
        expect("only the labelled container's logs are collected", found, f"e2e-labelled-{run}")
    finally:
        subprocess.run(["docker", "rm", "-f", *names], check=False, capture_output=True)


ALLOY_IMAGE = "grafana/alloy:v1.22.0"
SNAPPY = {"Content-Type": "application/x-protobuf", "Content-Encoding": "snappy"}
CLAIMS = """
// Beside the example, for the end-to-end run only: lines that claim to be another app's, by label and by metadata.
local.file_match "claims" {
  path_targets = [{"__path__" = "/claims/*.log", "app" = sys.env("OTHER_APP"), "service_name" = "keycloak", "job" = "keycloak"}]
}

loki.source.file "claims" {
  targets    = local.file_match.claims.targets
  forward_to = [loki.process.claims.receiver]
}

loki.process "claims" {
  forward_to = [loki.write.doorman.receiver]

  stage.logfmt {
    mapping = { "app" = "" }
  }

  stage.structured_metadata {
    values = { "app" = "" }
  }
}
"""


def varint(value: int) -> bytes:
    out = bytearray()
    while value > 0x7F:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    return bytes(out + bytes([value]))


def field(number: int, payload: bytes) -> bytes:
    return varint(number << 3 | 2) + varint(len(payload)) + payload


def one_line(line: str, at: float) -> bytes:
    """Loki's push protocol for one line dated `at` (epoch seconds), snappy-compressed as all literal."""
    timestamp = b"\x08" + varint(int(at)) + b"\x10" + varint(0)
    request = field(1, field(1, b'{service="probe"}') + field(2, field(1, timestamp) + field(2, line.encode())))
    return varint(len(request)) + bytes([63 << 2]) + (len(request) - 1).to_bytes(4, "little") + request


def in_loki(query: str) -> list[dict]:
    """Loki is not published: ask it from inside doorman's container."""
    script = (
        "import json,time,urllib.request,urllib.parse\n"
        f"q=urllib.parse.urlencode({{'query':{query!r},'start':str(int((time.time()-600)*1e9))}})\n"
        "print(json.dumps(json.load(urllib.request.urlopen('http://loki:3100/loki/api/v1/query_range?'+q))['data']['result']))\n"
    )
    return json.loads(inside_doorman(script) or "[]")


def apps_send_their_logs(run: str, sender: "App", other: "App", switch, person: str) -> list[str]:
    """An app's own Alloy, with the example configuration, sends its containers' lines to doorman."""
    marker, claim = f"remote-line-{run}", f"claimed-line-{run}"
    emitter, alloy = f"logs-remote-{run}", f"logs-alloy-{run}"
    folder = Path(tempfile.mkdtemp(prefix="doorman-e2e-"))
    (folder / "config").mkdir()
    (folder / "claims").mkdir()
    (folder / "config" / "remote-example.alloy").write_text((Path(__file__).parent / "alloy" / "remote-example.alloy").read_text())
    (folder / "config" / "claims.alloy").write_text(CLAIMS)
    (folder / "claims" / "claims.log").write_text(f"{claim} app={other.name}\n{claim} app={other.name} again\n")
    folder.chmod(0o755)
    for path in folder.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)
    environment = {
        "DOORMAN_LOGS_URL": "http://doorman:8000/logs",
        "DOORMAN_TOKEN_URL": "http://keycloak:8080/realms/doorman/protocol/openid-connect/token",
        "DOORMAN_CLIENT_ID": sender.name,
        "DOORMAN_CLIENT_SECRET": sender.secret,
        "OTHER_APP": other.name,
    }
    try:
        script = f"while true; do echo {marker}; sleep 2; done"
        start = ["docker", "run", "-d", "--rm"]
        subprocess.run(
            [*start, "--name", emitter, "--label", f"doorman.push={sender.name}", "alpine", "sh", "-c", script],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                *start,
                "--name",
                alloy,
                "--network",
                "doorman_default",
                *(part for name in environment for part in ("-e", name)),
                "-v",
                "/var/run/docker.sock:/var/run/docker.sock:ro",
                "-v",
                f"{folder / 'config'}:/etc/alloy:ro",
                "-v",
                f"{folder / 'claims'}:/claims:ro",
                ALLOY_IMAGE,
                "run",
                "--storage.path=/tmp/alloy",
                "/etc/alloy",
            ],
            check=True,
            capture_output=True,
            env=os.environ | environment,
        )
        mine, claimed = [], []
        for _ in range(30):
            time.sleep(3)
            mine = in_loki(f'{{app="{sender.name}"}} |= "{marker}"')
            claimed = in_loki(f'{{app="{sender.name}"}} |= "{claim}"')
            if mine and claimed:
                break
        expect("an app's own Alloy sends its container's lines, stored under the app's name", bool(mine), True)
        expect(
            "they keep their service and container beside them",
            {stream["stream"].get("container") for stream in mine},
            {emitter},
        )
        expect("this machine's Alloy leaves a container labelled for the app's own Alloy alone", in_loki(f'{{container="{emitter}"}}'), [])
        expect("lines claiming to be another app's land under the sender's name", bool(claimed), True)
        kept = {name for stream in claimed for name in stream["stream"]}
        expect("the claimed app, service name and job are dropped", kept <= {"app", "service", "container", "detected_level"}, True)
        expect("the claimed lines carry the sender's name", {stream["stream"]["app"] for stream in claimed}, {sender.name})
        expect("nothing lands under the other app's name", in_loki(f'{{app="{other.name}"}}'), [])
        expect("nothing passes for a local container", in_loki(f'{{service_name=~".+"}} |= "{run}"'), [])
    finally:
        subprocess.run(["docker", "rm", "-f", emitter, alloy], check=False, capture_output=True)
        subprocess.run(["rm", "-rf", str(folder)], check=False)

    def push(body: bytes, token: str = "", headers: dict | None = None) -> int:
        sent = {"Authorization": f"Bearer {token or sender.token()}", **(SNAPPY if headers is None else headers)}
        return httpx.post(f"{DOORMAN}/logs", content=body, headers=sent, timeout=30).status_code

    expect("a batch that says it unpacks to four gigabytes is refused unread", push(b"\x80\x80\x80\x80\x10"), 413)
    expect("a body over two megabytes is refused", push(b"\x00" * (2 * 1024 * 1024 + 1)), 413)
    expect("a body that is not the push protocol is refused", push(b"\x05\x10ab"), 400)
    expect("a body that is not what Alloy sends is refused", push(b"{}", headers={"Content-Type": "application/json"}), 415)
    expect("a person's token cannot push logs", push(b"", person), 401)
    expect("a line four minutes ahead is stored", push(one_line(f"ahead-{run}", time.time() + 240)), 204)
    expect(
        "a line Loki will never take, over an hour behind the newest, is refused for good",
        push(one_line(f"behind-{run}", time.time() - 58 * 60)),
        400,
    )
    held = sender.token()
    expect("disable the sender", switch(sender, "disable").status_code, 200)
    expect("a disabled app's logs are refused", push(b"", held), 401)
    expect("enable the sender again", switch(sender, "enable").status_code, 200)
    past_the_cut_off()
    expect("a token from before the disable cannot push logs", push(b"", held), 401)
    return [marker, claim]


async def main() -> None:
    run = secrets.token_hex(3)
    started = datetime.now(UTC).isoformat()
    operator = token({"grant_type": "password", "client_id": "doorman-operator", "username": "demo", "password": ENV["DEMO_USER_PASSWORD"]})
    operator_at = time.monotonic()
    as_operator = {"Authorization": f"Bearer {operator}"}

    def issue(name: str) -> httpx.Response:
        return httpx.post(f"{DOORMAN}/registration-tokens", json={"name": name}, headers=as_operator)

    expect("no token is issued for a reserved name", issue("doorman-extra").status_code, 422)
    apps = []
    for kind in ("billing", "reports"):
        issued = issue(f"{kind}-{run}").json()["token"]
        headers = {"Authorization": f"Bearer {issued}"}
        registering()
        elsewhere = httpx.post(f"{DOORMAN}/apps", json=definition(f"other-{run}"), headers=headers, timeout=30)
        expect("a registration token registers no other name", elsewhere.status_code, 401)
        registering()
        response = httpx.post(f"{DOORMAN}/apps", json=definition(f"{kind}-{run}"), headers=headers, timeout=30)
        expect(f"register {kind}, with the token the other name did not use up", response.status_code, 201)
        apps.append(App(response.json()["client_id"], response.json()["client_secret"]))
        registering()
        again = httpx.post(f"{DOORMAN}/apps", json=definition(f"{kind}-{run}"), headers=headers, timeout=30)
        expect("a registration token works once", again.status_code, 401)
    billing, reports = apps

    email, password = f"ana-{run}@example.com", secrets.token_urlsafe(18)
    ana = billing.call("POST", "/invitations", json={"email": email}).json()["user_id"]
    second = reports.call("POST", "/invitations", json={"email": email, "roles": ["viewer"]}).json()["user_id"]
    expect("one person is one account across apps", second, ana)

    mail = httpx.get(f"{MAILPIT}/api/v1/search", params={"query": f"to:{email}"}).json()
    expect("the invitation was emailed, again while unfinished", mail["messages_count"], 2)

    as_admin = admin_headers()
    account = {"firstName": "Ana", "lastName": "Test", "email": email, "emailVerified": True, "requiredActions": []}
    httpx.put(f"{KEYCLOAK}/admin/realms/doorman/users/{ana}", json=account, headers=as_admin).raise_for_status()
    httpx.put(
        f"{KEYCLOAK}/admin/realms/doorman/users/{ana}/reset-password",
        json={"type": "password", "value": password, "temporary": False},
        headers=as_admin,
    ).raise_for_status()

    user_token = sign_in(billing.name, billing.secret, email, password)
    seen = claims(user_token)
    expect("the token names only this app's roles", sorted(seen.get("resource_access", {})), [billing.name])
    expect("the token carries no realm roles", seen.get("realm_access"), None)
    expect("the token's audience", sorted(seen["aud"]), sorted([billing.name, "doorman-api"]))
    expect("the access token lasts five minutes", seen["exp"] - seen["iat"], 300)
    principal = await billing.client().verify(user_token)
    expect("the client accepts the member", (principal.user_id, sorted(principal.roles)), (ana, ["member"]))
    try:
        await reports.client().verify(user_token)
        expect("another app refuses the token", "accepted", "refused")
    except Unauthenticated:
        expect("another app refuses the token", "refused", "refused")
    stolen = httpx.put(f"{DOORMAN}/resources/invoice/x", headers={"Authorization": f"Bearer {user_token}"})
    expect("a signed-in person's token cannot call doorman", stolen.status_code, 401)
    operator_only = billing.call("POST", f"/apps/{reports.name}/disable")
    expect("an app cannot use operator endpoints", operator_only.status_code, 403)

    for item in ("123", "456"):
        expect(f"register invoice {item}", billing.call("PUT", f"/resources/invoice/{item}").status_code, 204)
    client = billing.client()
    expect("no permission before a grant", await client.items.can(ana, "invoice:edit", "123"), False)
    grant = f"/resources/invoice/123/grants/{ana}/editor"
    expect("grant on one item", billing.call("PUT", grant).status_code, 204)
    expect("granting twice is harmless", billing.call("PUT", grant).status_code, 204)
    expect("allowed on the granted item", await client.items.can(ana, "invoice:edit", "123"), True)
    expect("not on another item", await client.items.can(ana, "invoice:edit", "456"), False)
    expect("add an app-wide role", billing.call("PUT", f"/users/{ana}/roles/viewer").status_code, 204)
    expect("the app-wide role counts on every item", await client.items.can(ana, "invoice:view", "456"), True)

    expect("an app reads back the definition it registered", billing.call("GET", "/apps/self").json(), definition(billing.name))
    expect(
        "the item list holds the granted item", allowed_page(billing, ana, "invoice:edit").json(), {"resource_ids": ["123"], "next": None}
    )
    expect("and every item for an app-wide role", allowed_page(billing, ana, "invoice:view").json()["resource_ids"], ["123", "456"])
    held = billing.token()
    for number in range(120):
        billing.call("PUT", f"/resources/invoice/bulk-{number:03}", held)
    items = ["123", "456", *(f"bulk-{number:03}" for number in range(120))]
    expect("past what one batch of checks holds, the list is whole", every_listed(billing, ana, "invoice:view", 100), sorted(items))
    expect(
        "the list agrees with check on every item",
        every_listed(billing, ana, "invoice:view", 7),
        await checked(client, ana, "invoice:view", items),
    )
    first = allowed_page(billing, ana, "invoice:view", limit=2).json()
    expect("a long list comes in pages", (first["resource_ids"], first["next"]), (["123", "456"], "456"))
    stranger = "00000000-0000-4000-8000-000000000000"
    expect("an unknown person lists nothing", allowed_page(billing, stranger, "invoice:view").json(), {"resource_ids": [], "next": None})
    expect("an undeclared type is refused", allowed_page(billing, ana, "report:view").status_code, 422)
    expect("a page over a hundred is refused", allowed_page(billing, ana, "invoice:view", limit=101).status_code, 422)

    expect("the other app sees none of these resources", await reports.client().items.can(ana, "invoice:edit", "123"), False)
    expect("the other app cannot grant on them", reports.call("PUT", grant).status_code, 422)
    expect("the other app registers the same ID", reports.call("PUT", "/resources/invoice/123").status_code, 204)
    expect("same ID in the other app stays separate", await reports.client().items.can(ana, "invoice:edit", "123"), False)
    expect("the other app gets its own yes", await reports.client().items.can(ana, "invoice:view", "123"), True)
    expect("it registers an item of its own", reports.call("PUT", "/resources/invoice/only-reports").status_code, 204)
    expect("the first app cannot see it", await client.items.can(ana, "invoice:view", "only-reports"), False)
    expect("nor list it", "only-reports" in every_listed(billing, ana, "invoice:view", 100), False)
    expect("the other app lists its own items only", every_listed(reports, ana, "invoice:view", 100), ["123", "only-reports"])
    expect("each app reads back only its own definition", reports.call("GET", "/apps/self").json()["name"], reports.name)
    own = f"/resources/invoice/only-reports/grants/{ana}/editor"
    expect("nor grant on it", billing.call("PUT", own).status_code, 422)
    with ThreadPoolExecutor(8) as pool:
        codes = set(pool.map(lambda _: reports.call("PUT", f"/resources/invoice/123/grants/{ana}/editor").status_code, range(8)))
    expect("the same grant sent at once by many is one grant", codes, {204})
    await credits_hold(billing, reports, run)
    expect("registration made the app's callback scope", callback_scopes(billing.name), [f"callback-{billing.name}"])
    await callback_tokens(billing, reports)

    smaller = definition(billing.name, {"viewer": ["invoice:view"]})
    expect("a role in use cannot be removed", billing.call("PUT", "/apps/self", json=smaller).status_code, 409)
    expect("a refused update leaves the definition read back as it was", billing.call("GET", "/apps/self").json(), definition(billing.name))

    expect("revoke", billing.call("DELETE", grant).status_code, 204)
    expect("revoking twice is harmless", billing.call("DELETE", grant).status_code, 204)
    expect("denied after revoking", await client.items.can(ana, "invoice:edit", "123"), False)
    expect("an unused role can now be removed", billing.call("PUT", "/apps/self", json=smaller).status_code, 204)
    expect("the update is read back", billing.call("GET", "/apps/self").json(), smaller)
    logo = "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + bytes(16)).decode()
    branded = smaller | {"branding": {"title": f"Billing {run}", "logo": logo, "accent": "#7e57c2", "welcome": "Pay invoices."}}
    expect("an app adds branding", billing.call("PUT", "/apps/self", json=branded).status_code, 204)
    expect("branding is read back as sent", billing.call("GET", "/apps/self").json(), branded)
    expect(
        "the sign-in pages' theme receives it",
        brand_attributes(billing),
        {f"doorman.brand.{part}": value for part, value in branded["branding"].items()},
    )
    clash = definition(reports.name) | {"branding": {"title": billing.name.upper()}}
    expect("another app cannot take its name as a title", reports.call("PUT", "/apps/self", json=clash).status_code, 422)
    probe = definition(f"probe-{run}") | {"branding": {"title": billing.name}}
    registering()
    unknown = httpx.post(f"{DOORMAN}/apps", json=probe, headers={"Authorization": "Bearer x"}, timeout=30)
    expect("without a registration token nobody learns which names and titles exist", unknown.status_code, 401)
    ledger = definition(reports.name) | {"branding": {"title": f"ledger-{run}"}}
    expect("an app takes as its title a name nobody registered", reports.call("PUT", "/apps/self", json=ledger).status_code, 204)
    blocked = issue(f"ledger-{run}")
    expect(
        "no token is issued for a name another app has as its title, and the answer names that app",
        (blocked.status_code, reports.name in blocked.json()["detail"]),
        (409, True),
    )
    expect("it gives the title up", reports.call("PUT", "/apps/self", json=definition(reports.name)).status_code, 204)
    script = branded | {"branding": {"title": "<script>x</script>", "accent": "#ffff00"}}
    expect("a colour unreadable on white is refused", billing.call("PUT", "/apps/self", json=script).status_code, 422)
    expect("an app drops its branding", billing.call("PUT", "/apps/self", json=smaller).status_code, 204)
    expect("every brand attribute is gone: Keycloak removes one sent empty", brand_attributes(billing), {})
    expect("after a revoke the list is empty", every_listed(billing, ana, "invoice:edit", 100), [])
    expect("checks still work on the new model", await client.items.can(ana, "invoice:view", "456"), True)
    bo = billing.call("POST", "/invitations", json={"email": f"bo-{run}@example.com"}).json()["user_id"]
    expect("grant to a second person", billing.call("PUT", f"/resources/invoice/123/grants/{bo}/viewer").status_code, 204)
    expect("who may then view it", await client.items.can(bo, "invoice:view", "123"), True)
    expect("delete a resource with grants", billing.call("DELETE", "/resources/invoice/123").status_code, 204)
    billing.call("PUT", "/resources/invoice/123")
    expect("its grants did not survive it", await client.items.can(bo, "invoice:view", "123"), False)

    cy_email = f"cy-{run}@example.com"
    cy = billing.call("POST", "/invitations", json={"email": cy_email}).json()["user_id"]
    billing.call("PUT", "/resources/invoice/left")
    expect("grant to a third person", billing.call("PUT", f"/resources/invoice/left/grants/{cy}/viewer").status_code, 204)
    billing.call("PUT", f"/users/{cy}/roles/viewer")
    remove_by_hand(billing, cy, "member")
    members = {m["user_id"]: m for m in billing.call("GET", "/members").json()["members"]}
    expect(
        "the listing shows each person's address and roles", (members[ana]["email"], members[ana]["roles"]), (email, ["member", "viewer"])
    )
    expect("the listing shows a role held without membership", members[cy]["roles"], ["viewer"])
    listed = billing.call("GET", "/grants").json()["grants"]
    expect(
        "the grant listing shows the grant",
        {"resource_type": "invoice", "resource_id": "left", "user_id": cy, "role": "viewer"} in listed,
        True,
    )
    expect("removing someone no longer a member", billing.call("DELETE", f"/users/{cy}/roles/member").status_code, 204)
    expect("still deletes their grants", [g for g in billing.call("GET", "/grants").json()["grants"] if g["user_id"] == cy], [])
    expect("and their other roles", cy in {m["user_id"] for m in billing.call("GET", "/members").json()["members"]}, False)
    billing.call("POST", "/invitations", json={"email": cy_email})
    billing.call("PUT", f"/resources/invoice/left/grants/{cy}/viewer")
    billing.call("PUT", f"/users/{cy}/roles/viewer")
    remove_by_hand(billing, cy, "member")
    expect("invite after a removal by hand", billing.call("POST", "/invitations", json={"email": cy_email}).status_code, 200)
    expect("leftover grants are gone on re-invite", [g for g in billing.call("GET", "/grants").json()["grants"] if g["user_id"] == cy], [])
    expect("and give nothing", await client.items.can(cy, "invoice:view", "left"), False)
    roles = {m["user_id"]: m["roles"] for m in billing.call("GET", "/members").json()["members"]}
    expect("a role left by hand without membership is gone on re-invite", roles.get(cy), ["member"])

    before = sign_in_tokens(reports.name, reports.secret, email, password)
    expect("remove the person from reports", reports.call("DELETE", f"/users/{ana}/roles/member").status_code, 204)
    try:
        sign_in(reports.name, reports.secret, email, password)
        expect("a removed person cannot sign in to the app", "signed in", "refused")
    except RuntimeError as refusal:
        expect("a removed person cannot sign in to the app", str(refusal).endswith("403"), True)
    renewed = token(
        {
            "grant_type": "refresh_token",
            "client_id": reports.name,
            "client_secret": reports.secret,
            "refresh_token": before["refresh_token"],
        }
    )
    try:
        await reports.client().verify(renewed)
        expect("a token renewed after removal carries no role and is refused", "accepted", "refused")
    except NoAccess:
        expect("a token renewed after removal carries no role and is refused", "refused", "refused")
    expect("removed from one app, still in the other", await client.items.can(ana, "invoice:view", "456"), True)
    expect("a removed person lists nothing", allowed_page(reports, ana, "invoice:view").json(), {"resource_ids": [], "next": None})
    expect("invite again", reports.call("POST", "/invitations", json={"email": email}).status_code, 200)
    expect("old item grants stay gone", await reports.client().items.can(ana, "invoice:edit", "123"), False)

    operator_style = token({"grant_type": "password", "client_id": "doorman-operator", "username": email, "password": password})
    expect("the operator client's tokens carry no app roles", claims(operator_style).get("resource_access"), None)
    try:
        await billing.client().verify(operator_style)
        expect("an app refuses a token from the operator client", "accepted", "refused")
    except Unauthenticated:
        expect("an app refuses a token from the operator client", "refused", "refused")
    own_account = f"{REALM}/account/"
    console = sign_in("account-console", "", email, password, own_account)
    as_themselves = {"Authorization": f"Bearer {console}", "Accept": "application/json"}
    profile = {"username": email, "email": email, "firstName": "Renamed", "lastName": "Test"}
    allowed = httpx.post(own_account, json=profile, headers=as_themselves)
    expect("a person can change their own name", allowed.status_code, 204)
    refused = httpx.post(own_account, json=profile | {"email": f"victim-{run}@example.com"}, headers=as_themselves)
    expect("a person cannot change their own e-mail", refused.status_code, 400)
    stored = httpx.get(f"{KEYCLOAK}/admin/realms/doorman/users/{ana}", headers=admin_headers()).json()
    expect("the address is unchanged", stored["email"], email)
    realm = httpx.get(f"{KEYCLOAK}/admin/realms/doorman", headers=admin_headers()).json()
    expect(
        "nobody can sign up, and guessing is limited",
        (realm["registrationAllowed"], realm["bruteForceProtected"]),
        (False, True),
    )
    grafana = sign_in("grafana", ENV["GRAFANA_OIDC_SECRET"], "demo", ENV["DEMO_USER_PASSWORD"], "http://localhost:3000/login/generic_oauth")
    expect("Grafana still receives its roles", "grafana-admin" in claims(grafana).get("roles", []), True)

    httpx.put(f"{KEYCLOAK}/admin/realms/doorman/users/{ana}", json={"enabled": False}, headers=admin_headers()).raise_for_status()
    time.sleep(31)
    expect("a disabled account is denied within 30 seconds", await client.items.can(ana, "invoice:view", "456"), False)
    expect("and lists nothing", allowed_page(billing, ana, "invoice:view").json(), {"resource_ids": [], "next": None})

    operating = {"at": operator_at, "token": operator}

    def switch(app: App, what: str) -> httpx.Response:
        """An operator's change to the app. The operator's token is kept, so a change starts at once, and fetched again
        once it is 4 minutes old: it lasts 5, and the run outlasts it."""
        if time.monotonic() - operating["at"] > 240:
            form = {"grant_type": "password", "client_id": "doorman-operator", "username": "demo", "password": ENV["DEMO_USER_PASSWORD"]}
            operating.update(at=time.monotonic(), token=token(form))
        return httpx.post(f"{DOORMAN}/apps/{app.name}/{what}", headers={"Authorization": f"Bearer {operating['token']}"}, timeout=60)

    held = reports.token()
    expect("disable an app", switch(reports, "disable").status_code, 200)
    expect("a token it already holds is refused", reports.call("PUT", "/resources/invoice/9", held).status_code, 401)
    expect(
        "nor can it list or read its definition",
        (allowed_page(reports, ana, "invoice:view", held).status_code, reports.call("GET", "/apps/self", held).status_code),
        (401, 401),
    )
    try:
        reports.token()
        expect("a disabled app gets no new token", "issued", "refused")
    except httpx.HTTPStatusError:
        expect("a disabled app gets no new token", "refused", "refused")
    expect("enable it again", switch(reports, "enable").status_code, 200)
    past_the_cut_off()
    expect("a token from before the disable stays refused", reports.call("PUT", "/resources/invoice/9", held).status_code, 401)
    expect("an enabled app works again", reports.call("PUT", "/resources/invoice/9").status_code, 204)
    old, before_renewal = reports.secret, reports.token()
    reports.secret = switch(reports, "secret").json()["client_secret"]
    past_the_cut_off()
    expect("a token from before the renewal is refused", reports.call("PUT", "/resources/invoice/10", before_renewal).status_code, 401)
    expect("a renewed secret works", reports.call("PUT", "/resources/invoice/10").status_code, 204)
    try:
        App(reports.name, old).token()
        expect("the old secret stops working", "works", "refused")
    except httpx.HTTPStatusError:
        expect("the old secret stops working", "refused", "refused")

    # An app updating itself without pause must not undo what an operator does meanwhile.
    for round_number in range(3):
        busy = billing.token()
        mine = definition(billing.name, {"viewer": ["invoice:view"]})
        with ThreadPoolExecutor(6) as pool:
            updates = [pool.submit(billing.call, "PUT", "/apps/self", busy, json=mine) for _ in range(6)]
            renewed = switch(billing, "secret").json()["client_secret"]
            disabled = pool.submit(switch, billing, "disable")
            [update.result() for update in updates]
            disabled.result()
        expect(f"disable holds against concurrent updates, round {round_number + 1}", client_enabled(billing.name), False)
        switch(billing, "enable")
        old, billing.secret = billing.secret, renewed
        expect(
            f"renewal holds against concurrent updates, round {round_number + 1}",
            (can_sign_in(billing, renewed), can_sign_in(billing, old)),
            (True, False),
        )

    spare = issue(f"awkward-{run}").json()["token"]
    awkward = definition(f"awkward-{run}") | {"resource_types": {"self": ["view"]}, "roles": {}}
    registering()
    response = httpx.post(f"{DOORMAN}/apps", json=awkward, headers={"Authorization": f"Bearer {spare}"}, timeout=60)
    expect("a type name the permission store reserves is explained", response.status_code, 422)
    await failed_registration_leaves_no_scope(issue(f"stranded-{run}").json()["token"], f"stranded-{run}")

    expect("no token is issued for a name already registered", issue(billing.name).status_code, 409)
    twins, twin = [issue(f"twin-{run}").json()["token"] for _ in range(2)], None
    for number, (issued, wanted) in enumerate(zip(twins, (201, 409), strict=True)):
        registering()
        answer = httpx.post(f"{DOORMAN}/apps", json=definition(f"twin-{run}"), headers={"Authorization": f"Bearer {issued}"}, timeout=30)
        expect(f"a name taken after its token was issued is refused at registration ({number + 1})", answer.status_code, wanted)
        if answer.status_code == 201:
            twin = App(answer.json()["client_id"], answer.json()["client_secret"])

    registering()
    garbled = httpx.post(f"{DOORMAN}/apps", content=b"\xff\xfe", headers={"Content-Type": "text/plain", **as_operator})
    expect("a body that is not text is explained", garbled.status_code, 422)
    expect("the real lock holds", inside_doorman(LOCK_PROBE), "waited=True other=False refused=True again=True")
    expect("local redirect addresses are off unless asked for", inside_doorman(SETTINGS_PROBE), "False")
    containers_reach_the_logs(run)
    account = f"{KEYCLOAK}/admin/realms/doorman/users/{ana}"
    httpx.put(account, json={"enabled": True}, headers=admin_headers()).raise_for_status()
    person = sign_in(reports.name, reports.secret, email, password)
    httpx.put(account, json={"enabled": False}, headers=admin_headers()).raise_for_status()
    expect("the person's token is issued for the sending app", claims(person)["azp"], reports.name)
    pushed = apps_send_their_logs(run, reports, billing, switch, person)
    await jobs_are_delivered(billing, reports, run, started)
    await sends_are_paid_for(billing, run)
    if twin is None:
        expect("a third app is at hand for the events", None, "twin")
    else:
        await events_reach_subscribers(billing, reports, twin, run)
    await the_features_meet(billing, reports, switch, run, (ana, email, password))
    try:
        httpx.get("http://localhost:3100/ready", timeout=3)
        expect("Loki is not published", "reachable", "unreachable")
    except httpx.TransportError:
        expect("Loki is not published", "unreachable", "unreachable")
    service = subprocess.run(
        ["docker", "compose", "logs", "doorman", "--no-log-prefix", "--since", started], capture_output=True, text=True, check=True
    ).stdout
    expect("every doorman log line is JSON", [line for line in service.splitlines() if not is_json(line)][:3], [])
    expect("the run's requests are in the log", "/invitations" in service, True)
    expect("no pushed line is in doorman's logs", [line for line in pushed if line in service], [])
    expect("no invited address is in doorman's logs", any(form in service for form in (email, quote(email, safe=""))), False)
    expect("no job payload is in doorman's logs", any(form in service for form in ("ação", json.dumps("ação").strip('"'))), False)
    expect("no event payload is in doorman's logs", f"skip-payload-{run}" in service, False)

    sys.stdout.write(f"\n{len(failures)} failure(s)\n")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
