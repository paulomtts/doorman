"""Once, for a realm made before doorman's theme and members-only sign-in: Keycloak reads the realm file only when it
first creates the realm.

    uv run --project clients/python python deploy/keycloak/members_only.py

It runs as Keycloak's bootstrap administrator (KEYCLOAK_ADMIN_PASSWORD, from the environment or the root .env; the user
is KEYCLOAK_ADMIN_USER, by default `admin`), against KEYCLOAK_URL (by default http://localhost:8080). Keycloak must be
the image built from deploy/keycloak, which holds the theme and the require-app-member step.

It takes the flows, the client policy and the realm settings from deploy/keycloak/doorman-realm.json, adds only what is
missing, and changes nothing it did not make: a flow, profile or policy of the same name that differs stops it. Running
it again changes nothing. It never prints a secret.
"""

import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
REALM_FILE = Path(__file__).with_name("doorman-realm.json")
STEP = "require-app-member"
SETTINGS = ("loginTheme", "resetCredentialsFlow")


class Stop(Exception):
    """Something is not as this script expects; nothing more is changed."""


def environment(name: str, default: str | None = None) -> str:
    if name in os.environ:
        return os.environ[name]
    env = ROOT / ".env"
    values = dict(line.split("=", 1) for line in env.read_text().splitlines() if "=" in line) if env.exists() else {}
    if name in values:
        return values[name].strip().strip('"')
    if default is None:
        raise Stop(f"{name} is not set.")
    return default


class Admin:
    def __init__(self, url: str, user: str, password: str, realm: str):
        form = {"grant_type": "password", "client_id": "admin-cli", "username": user, "password": password}
        response = httpx.post(f"{url}/realms/master/protocol/openid-connect/token", data=form, timeout=30)
        if response.status_code != 200:
            raise Stop(f"Keycloak refused the bootstrap administrator ({response.status_code}).")
        self._client = httpx.Client(base_url=url, headers={"Authorization": f"Bearer {response.json()['access_token']}"}, timeout=30)
        self.realm = f"/admin/realms/{realm}"

    def __call__(self, method: str, path: str, **options: object) -> httpx.Response:
        response = self._client.request(method, path if path.startswith("/admin/") else self.realm + path, **options)
        if response.status_code >= 400:
            raise Stop(f"{method} {path} answered {response.status_code}: {response.text[:200]}")
        return response


def shape(flows: dict[str, dict], alias: str, level: int = 0) -> list[tuple]:
    """A flow as Keycloak lists its executions: depth, step or sub-flow, requirement, configuration."""
    rows = []
    for execution in sorted(flows[alias]["authenticationExecutions"], key=lambda item: item["priority"]):
        if execution["authenticatorFlow"]:
            rows.append((level, "flow:" + execution["flowAlias"], execution["requirement"], None))
            rows += shape(flows, execution["flowAlias"], level + 1)
        else:
            rows.append((level, execution["authenticator"], execution["requirement"], execution.get("authenticatorConfig")))
    return rows


def live_shape(admin: Admin, alias: str) -> list[tuple]:
    rows = []
    for execution in admin("GET", f"/authentication/flows/{quote(alias)}/executions").json():
        config = execution.get("authenticationConfig")
        name = admin("GET", f"/authentication/config/{config}").json()["alias"] if config else None
        step = "flow:" + execution["displayName"] if execution.get("authenticationFlow") else execution["providerId"]
        rows.append((execution["level"], step, execution["requirement"], name))
    return rows


def quote(alias: str) -> str:
    return httpx.URL("/" + alias).raw_path.decode()[1:]


def build(admin: Admin, flows: dict[str, dict], configs: dict[str, dict], alias: str) -> None:
    """Adds the flow's steps in order, then sets each one's requirement and configuration."""
    for execution in sorted(flows[alias]["authenticationExecutions"], key=lambda item: item["priority"]):
        if execution["authenticatorFlow"]:
            child = flows[execution["flowAlias"]]
            body = {"alias": child["alias"], "description": child["description"], "type": child["providerId"]}
            admin("POST", f"/authentication/flows/{quote(alias)}/executions/flow", json=body)
        else:
            admin("POST", f"/authentication/flows/{quote(alias)}/executions/execution", json={"provider": execution["authenticator"]})
        made = admin("GET", f"/authentication/flows/{quote(alias)}/executions").json()
        mine = [item for item in made if item["level"] == 0][-1]
        admin("PUT", f"/authentication/flows/{quote(alias)}/executions", json={**mine, "requirement": execution["requirement"]})
        if execution.get("authenticatorConfig"):
            config = configs[execution["authenticatorConfig"]]
            admin("POST", f"/authentication/executions/{mine['id']}/config", json={"alias": config["alias"], "config": config["config"]})
        if execution["authenticatorFlow"]:
            build(admin, flows, configs, execution["flowAlias"])


def ensure_flow(admin: Admin, flows: dict[str, dict], configs: dict[str, dict], alias: str) -> str:
    existing = {flow["alias"] for flow in admin("GET", "/authentication/flows").json()}
    wanted = shape(flows, alias)
    if alias in existing:
        if live_shape(admin, alias) != wanted:
            raise Stop(f"The flow '{alias}' exists but differs from the realm file; compare it by hand.")
        return f"flow {alias}: already in place"
    body = {key: flows[alias][key] for key in ("alias", "description", "providerId", "topLevel", "builtIn")}
    admin("POST", "/authentication/flows", json=body)
    try:
        build(admin, flows, configs, alias)
        if live_shape(admin, alias) != wanted:
            raise Stop(f"The flow '{alias}' was not made as the realm file says.")
    except Stop:
        flow_id = next(flow["id"] for flow in admin("GET", "/authentication/flows").json() if flow["alias"] == alias)
        admin("DELETE", f"/authentication/flows/{flow_id}")
        raise
    return f"flow {alias}: made"


def ensure_listed(admin: Admin, path: str, key: str, wanted: list[dict]) -> str:
    """Client profiles or policies: adds ours to the realm's own, keeping every other one."""
    current = admin("GET", path).json().get(key, [])
    names = {item["name"]: item for item in current}
    missing = []
    for item in wanted:
        if item["name"] not in names:
            missing.append(item)
        elif comparable(names[item["name"]]) != comparable(item):
            raise Stop(f"The client {key[:-1]} '{item['name']}' exists but differs from the realm file; compare it by hand.")
    if not missing:
        return f"client {key}: already in place"
    admin("PUT", path, json={key: current + missing})
    return f"client {key}: added {', '.join(item['name'] for item in missing)}"


def comparable(item: dict) -> str:
    return json.dumps({key: value for key, value in item.items() if key != "description"}, sort_keys=True)


def main() -> None:
    url = environment("KEYCLOAK_URL", "http://localhost:8080").rstrip("/")
    wanted = json.loads(REALM_FILE.read_text())
    admin = Admin(url, environment("KEYCLOAK_ADMIN_USER", "admin"), environment("KEYCLOAK_ADMIN_PASSWORD"), wanted["realm"])
    steps = {provider["id"] for provider in admin("GET", "/authentication/authenticator-providers").json()}
    themes = {theme["name"] for theme in admin("GET", "/admin/serverinfo").json()["themes"]["login"]}
    if STEP not in steps or "doorman" not in themes:
        raise Stop("This Keycloak lacks doorman's theme or its require-app-member step: run the image built from deploy/keycloak.")
    flows = {flow["alias"]: flow for flow in wanted["authenticationFlows"]}
    configs = {config["alias"]: config for config in wanted["authenticatorConfig"]}
    done = [ensure_flow(admin, flows, configs, alias) for alias, flow in flows.items() if flow["topLevel"]]
    done.append(ensure_listed(admin, "/client-policies/profiles", "profiles", wanted["clientProfiles"]["profiles"]))
    done.append(ensure_listed(admin, "/client-policies/policies", "policies", wanted["clientPolicies"]["policies"]))
    realm = admin("GET", "").json()
    attributes = realm.get("attributes") or {}
    changes = {key: wanted[key] for key in SETTINGS if realm.get(key) != wanted[key]}
    if attributes.get("darkMode") != wanted["attributes"]["darkMode"]:
        changes["attributes"] = {**attributes, "darkMode": wanted["attributes"]["darkMode"]}
    if changes:
        admin("PUT", "", json=changes)
    done.append(f"realm settings: {'set ' + ', '.join(sorted(changes)) if changes else 'already in place'}")
    sys.stdout.write("\n".join(done) + "\n")


if __name__ == "__main__":
    try:
        main()
    except Stop as stop:
        sys.stderr.write(f"stopped: {stop}\n")
        sys.exit(1)
