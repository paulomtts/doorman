"""End-to-end run against the local Compose stack, using the client package as an app would.

    uv run --project clients/python python deploy/e2e.py

It reads local secrets from .env, creates throwaway apps, people and containers, and never prints a secret. Run it at most
once a minute: the registration limit is per address.
"""

import asyncio
import base64
import hashlib
import html
import json
import re
import secrets
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

import httpx
from doorman_client import Doorman, NoAccess, Unauthenticated

KEYCLOAK = "http://localhost:8080"
REALM = f"{KEYCLOAK}/realms/doorman"
DOORMAN = "http://localhost:8000"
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
    """Authorization code with PKCE, filling in Keycloak's login form as a browser would."""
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
    return token(
        {
            "grant_type": "authorization_code",
            "client_id": client_id,
            "client_secret": secret,
            "code": code,
            "redirect_uri": callback,
            "code_verifier": verifier,
        }
    )


def admin_headers() -> dict:
    """Keycloak's own administrator, used only to set the scene and to look at what really happened."""
    form = {"grant_type": "password", "client_id": "admin-cli", "username": "admin", "password": ENV["KEYCLOAK_ADMIN_PASSWORD"]}
    return {"Authorization": f"Bearer {token(form, f'{KEYCLOAK}/realms/master')}"}


def client_enabled(name: str) -> bool:
    clients = httpx.get(f"{KEYCLOAK}/admin/realms/doorman/clients", params={"clientId": name}, headers=admin_headers())
    return clients.json()[0]["enabled"]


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
        return Doorman(REALM, DOORMAN, self.name, self.secret)


def definition(name: str, roles: dict | None = None) -> dict:
    return {
        "name": name,
        "redirect_uris": [CALLBACK],
        "home_url": "http://localhost:9999/",
        "resource_types": {"invoice": ["view", "edit"]},
        "roles": {"viewer": ["invoice:view"], "editor": ["invoice:view", "invoice:edit"]} if roles is None else roles,
    }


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


async def main() -> None:
    run = secrets.token_hex(3)
    started = datetime.now(UTC).isoformat()
    operator = token({"grant_type": "password", "client_id": "doorman-operator", "username": "demo", "password": ENV["DEMO_USER_PASSWORD"]})
    as_operator = {"Authorization": f"Bearer {operator}"}

    apps = []
    for kind in ("billing", "reports"):
        issued = httpx.post(f"{DOORMAN}/registration-tokens", headers=as_operator).json()["token"]
        headers = {"Authorization": f"Bearer {issued}"}
        response = httpx.post(f"{DOORMAN}/apps", json=definition(f"{kind}-{run}"), headers=headers, timeout=30)
        expect(f"register {kind}", response.status_code, 201)
        apps.append(App(response.json()["client_id"], response.json()["client_secret"]))
        again = httpx.post(f"{DOORMAN}/apps", json=definition(f"other-{run}"), headers=headers, timeout=30)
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
    expect("no permission before a grant", await client.can(ana, "invoice:edit", "invoice", "123"), False)
    grant = f"/resources/invoice/123/grants/{ana}/editor"
    expect("grant on one item", billing.call("PUT", grant).status_code, 204)
    expect("granting twice is harmless", billing.call("PUT", grant).status_code, 204)
    expect("allowed on the granted item", await client.can(ana, "invoice:edit", "invoice", "123"), True)
    expect("not on another item", await client.can(ana, "invoice:edit", "invoice", "456"), False)
    expect("add an app-wide role", billing.call("PUT", f"/users/{ana}/roles/viewer").status_code, 204)
    expect("the app-wide role counts on every item", await client.can(ana, "invoice:view", "invoice", "456"), True)

    expect("the other app sees none of these resources", await reports.client().can(ana, "invoice:edit", "invoice", "123"), False)
    expect("the other app cannot grant on them", reports.call("PUT", grant).status_code, 422)
    expect("the other app registers the same ID", reports.call("PUT", "/resources/invoice/123").status_code, 204)
    expect("same ID in the other app stays separate", await reports.client().can(ana, "invoice:edit", "invoice", "123"), False)
    expect("the other app gets its own yes", await reports.client().can(ana, "invoice:view", "invoice", "123"), True)
    expect("it registers an item of its own", reports.call("PUT", "/resources/invoice/only-reports").status_code, 204)
    expect("the first app cannot see it", await client.can(ana, "invoice:view", "invoice", "only-reports"), False)
    own = f"/resources/invoice/only-reports/grants/{ana}/editor"
    expect("nor grant on it", billing.call("PUT", own).status_code, 422)
    with ThreadPoolExecutor(8) as pool:
        codes = set(pool.map(lambda _: reports.call("PUT", f"/resources/invoice/123/grants/{ana}/editor").status_code, range(8)))
    expect("the same grant sent at once by many is one grant", codes, {204})

    smaller = definition(billing.name, {"viewer": ["invoice:view"]})
    expect("a role in use cannot be removed", billing.call("PUT", "/apps/self", json=smaller).status_code, 409)

    expect("revoke", billing.call("DELETE", grant).status_code, 204)
    expect("revoking twice is harmless", billing.call("DELETE", grant).status_code, 204)
    expect("denied after revoking", await client.can(ana, "invoice:edit", "invoice", "123"), False)
    expect("an unused role can now be removed", billing.call("PUT", "/apps/self", json=smaller).status_code, 204)
    expect("checks still work on the new model", await client.can(ana, "invoice:view", "invoice", "456"), True)
    bo = billing.call("POST", "/invitations", json={"email": f"bo-{run}@example.com"}).json()["user_id"]
    expect("grant to a second person", billing.call("PUT", f"/resources/invoice/123/grants/{bo}/viewer").status_code, 204)
    expect("who may then view it", await client.can(bo, "invoice:view", "invoice", "123"), True)
    expect("delete a resource with grants", billing.call("DELETE", "/resources/invoice/123").status_code, 204)
    billing.call("PUT", "/resources/invoice/123")
    expect("its grants did not survive it", await client.can(bo, "invoice:view", "invoice", "123"), False)

    expect("remove the person from reports", reports.call("DELETE", f"/users/{ana}/roles/member").status_code, 204)
    reports_token = sign_in(reports.name, reports.secret, email, password)
    try:
        await reports.client().verify(reports_token)
        expect("a person with no role is refused", "accepted", "refused")
    except NoAccess:
        expect("a person with no role is refused", "refused", "refused")
    expect("removed from one app, still in the other", await client.can(ana, "invoice:view", "invoice", "456"), True)
    expect("invite again", reports.call("POST", "/invitations", json={"email": email}).status_code, 200)
    expect("old item grants stay gone", await reports.client().can(ana, "invoice:edit", "invoice", "123"), False)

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
    expect("a disabled account is denied within 30 seconds", await client.can(ana, "invoice:view", "invoice", "456"), False)

    def switch(app: App, what: str) -> httpx.Response:
        return httpx.post(f"{DOORMAN}/apps/{app.name}/{what}", headers=as_operator, timeout=60)

    held = reports.token()
    expect("disable an app", switch(reports, "disable").status_code, 200)
    expect("a token it already holds is refused", reports.call("PUT", "/resources/invoice/9", held).status_code, 401)
    try:
        reports.token()
        expect("a disabled app gets no new token", "issued", "refused")
    except httpx.HTTPStatusError:
        expect("a disabled app gets no new token", "refused", "refused")
    expect("enable it again", switch(reports, "enable").status_code, 200)
    expect("an enabled app works again", reports.call("PUT", "/resources/invoice/9").status_code, 204)
    old = reports.secret
    reports.secret = switch(reports, "secret").json()["client_secret"]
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

    spare = httpx.post(f"{DOORMAN}/registration-tokens", headers=as_operator).json()["token"]
    awkward = definition(f"awkward-{run}") | {"resource_types": {"self": ["view"]}, "roles": {}}
    response = httpx.post(f"{DOORMAN}/apps", json=awkward, headers={"Authorization": f"Bearer {spare}"}, timeout=60)
    expect("a type name the permission store reserves is explained", response.status_code, 422)

    taken = httpx.post(f"{DOORMAN}/registration-tokens", headers=as_operator).json()["token"]
    duplicate = httpx.post(f"{DOORMAN}/apps", json=definition(billing.name), headers={"Authorization": f"Bearer {taken}"}, timeout=30)
    expect("a taken name is refused", duplicate.status_code, 409)

    garbled = httpx.post(f"{DOORMAN}/apps", content=b"\xff\xfe", headers={"Content-Type": "text/plain", **as_operator})
    expect("a body that is not text is explained", garbled.status_code, 422)
    expect("the real lock holds", inside_doorman(LOCK_PROBE), "waited=True other=False refused=True again=True")
    expect("local redirect addresses are off unless asked for", inside_doorman(SETTINGS_PROBE), "False")
    containers_reach_the_logs(run)
    service = subprocess.run(
        ["docker", "compose", "logs", "doorman", "--no-log-prefix", "--since", started], capture_output=True, text=True, check=True
    ).stdout
    expect("every doorman log line is JSON", [line for line in service.splitlines() if not is_json(line)][:3], [])
    expect("the run's requests are in the log", "/invitations" in service, True)
    expect("no invited address is in doorman's logs", any(form in service for form in (email, quote(email, safe=""))), False)

    sys.stdout.write(f"\n{len(failures)} failure(s)\n")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    asyncio.run(main())
