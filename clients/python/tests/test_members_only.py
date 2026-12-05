"""deploy/keycloak/members_only.py, the one-time step for a realm made before members-only sign-in, against a Keycloak
admin API answered in memory. It runs with this project's environment, so its test lives here."""

import importlib.util
import json
from pathlib import Path
from urllib.parse import unquote

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "deploy" / "keycloak" / "members_only.py"
SPEC = importlib.util.spec_from_file_location("members_only", SCRIPT)
members_only = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(members_only)

REALM = json.loads(members_only.REALM_FILE.read_text())
FLOWS = {flow["alias"]: flow for flow in REALM["authenticationFlows"]}
CONFIGS = {config["alias"]: config for config in REALM["authenticatorConfig"]}


class Answer:
    def __init__(self, body: object = None):
        self._body = body

    def json(self) -> object:
        return self._body


class StubAdmin:
    """The admin endpoints the script uses, keeping flows as Keycloak does: each flow a list of executions, a sub-flow
    execution pointing at its own flow."""

    def __init__(self):
        self.flows: dict[str, dict] = {}
        self.configs: dict[str, str] = {}
        self.sent: list[tuple[str, str, object]] = []
        self._next = 0

    def _id(self) -> str:
        self._next += 1
        return f"id-{self._next}"

    def _flow(self, alias: str, top: bool) -> dict:
        flow = {"id": self._id(), "alias": alias, "topLevel": top, "executions": []}
        self.flows[alias] = flow
        return flow

    def _listed(self, alias: str, level: int = 0) -> list[dict]:
        rows = []
        for execution in self.flows[alias]["executions"]:
            rows.append({**execution, "level": level})
            if execution.get("authenticationFlow"):
                rows += self._listed(execution["displayName"], level + 1)
        return rows

    def __call__(self, method: str, path: str, json: object = None) -> Answer:
        self.sent.append((method, path, json))
        parts = [unquote(part) for part in path.strip("/").split("/")]
        if path == "/authentication/flows":
            if method == "GET":
                return Answer([{"id": flow["id"], "alias": flow["alias"]} for flow in self.flows.values() if flow["topLevel"]])
            self._flow(json["alias"], True)
            return Answer()
        if parts[:2] == ["authentication", "flows"] and method == "DELETE":
            alias = next(alias for alias, flow in self.flows.items() if flow["id"] == parts[2])
            del self.flows[alias]
            return Answer()
        if parts[:2] == ["authentication", "flows"] and parts[3] == "executions":
            alias = parts[2]
            if method == "GET":
                return Answer(self._listed(alias))
            if method == "PUT":
                for execution in self.flows[alias]["executions"]:
                    if execution["id"] == json["id"]:
                        execution["requirement"] = json["requirement"]
                return Answer()
            if parts[4] == "flow":
                self._flow(json["alias"], False)
                row = {"displayName": json["alias"], "providerId": json.get("provider"), "authenticationFlow": True}
            else:
                row = {"displayName": json["provider"], "providerId": json["provider"]}
            self.flows[alias]["executions"].append({"id": self._id(), "requirement": "DISABLED", **row})
            return Answer()
        if parts[:2] == ["authentication", "executions"] and parts[3] == "config":
            config_id = self._id()
            self.configs[config_id] = json["alias"]
            for flow in self.flows.values():
                for execution in flow["executions"]:
                    if execution["id"] == parts[2]:
                        execution["authenticationConfig"] = config_id
            return Answer()
        if parts[:2] == ["authentication", "config"]:
            return Answer({"alias": self.configs[parts[2]]})
        raise AssertionError(f"unexpected {method} {path}")


def test_the_realm_files_browser_flow_has_the_shape_the_spec_names():
    assert members_only.shape(FLOWS, "app-browser") == [
        (0, "flow:app-browser sign-in", "REQUIRED", None),
        (1, "auth-cookie", "ALTERNATIVE", None),
        (1, "flow:app-browser forms", "ALTERNATIVE", None),
        (2, "auth-username-password-form", "REQUIRED", None),
        (2, "flow:app-browser conditional otp", "CONDITIONAL", None),
        (3, "conditional-user-configured", "REQUIRED", None),
        (3, "auth-otp-form", "REQUIRED", None),
        (0, "require-app-member", "REQUIRED", "app-browser members only"),
    ]


def test_the_reset_flow_ends_with_the_member_step_letting_clients_without_the_role_through():
    rows = members_only.shape(FLOWS, "app-reset-credentials")
    assert rows[-1] == (0, "require-app-member", "REQUIRED", "app-reset-credentials members only")
    assert CONFIGS["app-reset-credentials members only"]["config"] == {"clients-without-member-role": "allow"}


@pytest.mark.parametrize("alias", ["app-browser", "app-reset-credentials"])
def test_a_missing_flow_is_made_as_the_realm_file_says(alias):
    admin = StubAdmin()
    assert members_only.ensure_flow(admin, FLOWS, CONFIGS, alias) == f"flow {alias}: made"
    assert members_only.live_shape(admin, alias) == members_only.shape(FLOWS, alias)


def test_sub_flows_are_made_as_plain_flows_without_a_form_provider():
    admin = StubAdmin()
    members_only.ensure_flow(admin, FLOWS, CONFIGS, "app-browser")
    bodies = [body for method, path, body in admin.sent if path.endswith("/executions/flow")]
    assert [body["alias"] for body in bodies] == ["app-browser sign-in", "app-browser forms", "app-browser conditional otp"]
    assert all(body["type"] == "basic-flow" and "provider" not in body for body in bodies)


def test_running_again_changes_nothing():
    admin = StubAdmin()
    members_only.ensure_flow(admin, FLOWS, CONFIGS, "app-browser")
    before = len(admin.sent)
    assert members_only.ensure_flow(admin, FLOWS, CONFIGS, "app-browser") == "flow app-browser: already in place"
    assert all(method == "GET" for method, _, _ in admin.sent[before:])


def test_a_flow_of_the_same_name_that_differs_stops_it_and_is_left_alone():
    admin = StubAdmin()
    members_only.ensure_flow(admin, FLOWS, CONFIGS, "app-browser")
    admin.flows["app-browser"]["executions"].pop()
    with pytest.raises(members_only.Stop, match="differs"):
        members_only.ensure_flow(admin, FLOWS, CONFIGS, "app-browser")
    assert "app-browser" in admin.flows


def test_client_policies_are_added_beside_the_realms_own():
    policies = REALM["clientPolicies"]["policies"]
    other = {"name": "someone-elses", "enabled": True, "conditions": [], "profiles": []}
    stored = {"policies": [other]}

    def admin(method, path, json=None):
        if method == "PUT":
            stored.update(json)
        return Answer(dict(stored))

    assert members_only.ensure_listed(admin, "/client-policies/policies", "policies", policies).startswith("client policies: added")
    assert stored["policies"] == [other, *policies]
    assert members_only.ensure_listed(admin, "/client-policies/policies", "policies", policies) == "client policies: already in place"


def test_a_client_policy_of_the_same_name_that_differs_stops_it():
    policy = REALM["clientPolicies"]["policies"][0]
    changed = {**policy, "enabled": not policy.get("enabled", True)}

    def admin(method, path, json=None):
        assert method == "GET"
        return Answer({"policies": [changed]})

    with pytest.raises(members_only.Stop, match="differs"):
        members_only.ensure_listed(admin, "/client-policies/policies", "policies", [policy])
