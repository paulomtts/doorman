"""Every route doorman serves, called through the SDK: what is sent, and what comes back."""

import re
from datetime import UTC, datetime

import httpx
import pytest
from conftest import DEFINITION, DOORMAN, OTHER_USER, REALM, USER, a_token

import doorman_client
from doorman_client import (
    MINUTE,
    Balance,
    Definition,
    DeliveryStatus,
    Doorman,
    Grant,
    Member,
    Principal,
    Published,
    RegistrationToken,
    Sent,
    Steady,
    Subscription,
    Take,
)
from doorman_client.routes import ROUTES

PRINCIPAL = Principal(USER, frozenset({"member"}), {})
DELIVERY = {
    "id": "d1",
    "kind": "job",
    "to": "shop",
    "name": "print-label",
    "status": "delivered",
    "attempts": 1,
    "http_status": 204,
    "publication": None,
}
STATUS = DeliveryStatus("d1", "job", "shop", "print-label", "delivered", 1, 204, None)
BALANCE = {"name": "api", "amount": 44, "capacity": 100, "refill": {"mode": "steady", "amount": 10, "per": 60}}
DEFINED = {
    "name": "billing",
    "redirect_uris": ["https://billing.example.com/callback"],
    "home_url": None,
    "resource_types": {"invoice": ["edit", "view"]},
    "roles": {"editor": ["invoice:edit", "invoice:view"], "viewer": ["invoice:view"]},
}

APP_CALLS = [
    pytest.param(lambda d: d.health(), ("GET", "/health"), "/health", None, httpx.Response(200, json={"status": "ok"}), True, id="health"),
    pytest.param(
        lambda d: d.definition.read(),
        ("GET", "/apps/self"),
        "/apps/self",
        None,
        httpx.Response(200, json=DEFINED),
        Definition("billing", ["https://billing.example.com/callback"], DEFINED["resource_types"], DEFINED["roles"]),
        id="read the definition",
    ),
    pytest.param(
        lambda d: d.definition.update(), ("PUT", "/apps/self"), "/apps/self", DEFINED, httpx.Response(204), None, id="update the definition"
    ),
    pytest.param(
        lambda d: d.items.register("invoice", "7"),
        ("PUT", "/resources/{kind}/{resource_id}"),
        "/resources/invoice/7",
        None,
        httpx.Response(204),
        None,
        id="register an item",
    ),
    pytest.param(
        lambda d: d.items.delete("invoice", "7"),
        ("DELETE", "/resources/{kind}/{resource_id}"),
        "/resources/invoice/7",
        None,
        httpx.Response(204),
        None,
        id="delete an item",
    ),
    pytest.param(
        lambda d: d.items.grant("invoice", "7", PRINCIPAL, "editor"),
        ("PUT", "/resources/{kind}/{resource_id}/grants/{user_id}/{role}"),
        f"/resources/invoice/7/grants/{USER}/editor",
        None,
        httpx.Response(204),
        None,
        id="grant",
    ),
    pytest.param(
        lambda d: d.items.revoke("invoice", "7", USER, "editor"),
        ("DELETE", "/resources/{kind}/{resource_id}/grants/{user_id}/{role}"),
        f"/resources/invoice/7/grants/{USER}/editor",
        None,
        httpx.Response(204),
        None,
        id="revoke",
    ),
    pytest.param(
        lambda d: d.items.register("invoice", ["7", "8"], owner=PRINCIPAL, role="editor"),
        ("POST", "/resources/{kind}/register"),
        "/resources/invoice/register",
        {"ids": ["7", "8"], "owner": USER, "role": "editor"},
        httpx.Response(204),
        None,
        id="register items",
    ),
    pytest.param(
        lambda d: d.items.delete("invoice", ("7", "8", "7")),
        ("POST", "/resources/{kind}/delete"),
        "/resources/invoice/delete",
        {"ids": ["7", "8"]},
        httpx.Response(204),
        None,
        id="delete items",
    ),
    pytest.param(
        lambda d: d.items.grant("invoice", "7", [PRINCIPAL, OTHER_USER], "editor"),
        ("POST", "/resources/{kind}/{resource_id}/grant"),
        "/resources/invoice/7/grant",
        {"user_ids": [USER, OTHER_USER], "roles": ["editor"]},
        httpx.Response(204),
        None,
        id="grant to several people",
    ),
    pytest.param(
        lambda d: d.items.revoke("invoice", "7", USER, ["editor", "viewer"]),
        ("POST", "/resources/{kind}/{resource_id}/revoke"),
        "/resources/invoice/7/revoke",
        {"user_ids": [USER], "roles": ["editor", "viewer"]},
        httpx.Response(204),
        None,
        id="revoke several roles",
    ),
    pytest.param(
        lambda d: d.items.can(USER, "invoice:view", "7"),
        ("POST", "/check"),
        "/check",
        {"user_id": USER, "permission": "invoice:view", "resource_type": "invoice", "resource_id": "7"},
        httpx.Response(200, json={"allowed": True}),
        True,
        id="check",
    ),
    pytest.param(
        lambda d: d.items.can(USER, ["invoice:view", "invoice:edit"], "7"),
        ("POST", "/check"),
        "/check",
        {"user_id": USER, "permission": ["invoice:view", "invoice:edit"], "resource_type": "invoice", "resource_id": "7"},
        httpx.Response(200, json={"allowed": {"invoice:view": True, "invoice:edit": False}}),
        {"invoice:view": True, "invoice:edit": False},
        id="check several permissions",
    ),
    pytest.param(
        lambda d: collect(d.items.visible_to(USER, "invoice:view")),
        ("POST", "/check/list"),
        "/check/list",
        {"user_id": USER, "permission": "invoice:view", "resource_type": "invoice", "after": None, "limit": 100},
        httpx.Response(200, json={"resource_ids": ["1", "2"], "next": None}),
        ["1", "2"],
        id="visible items",
    ),
    pytest.param(
        lambda d: d.items.grants(),
        ("GET", "/grants"),
        "/grants",
        None,
        httpx.Response(200, json={"grants": [{"resource_type": "invoice", "resource_id": "7", "user_id": USER, "role": "editor"}]}),
        [Grant("invoice", "7", USER, "editor")],
        id="list grants",
    ),
    pytest.param(
        lambda d: d.members.invite("ana@example.com", ["viewer"]),
        ("POST", "/invitations"),
        "/invitations",
        {"email": "ana@example.com", "roles": ["viewer"]},
        httpx.Response(200, json={"user_id": USER}),
        USER,
        id="invite",
    ),
    pytest.param(
        lambda d: d.members.invite(["ana@example.com", "bo@example.com"], "viewer"),
        ("POST", "/invitations"),
        "/invitations",
        {"email": ["ana@example.com", "bo@example.com"], "roles": ["viewer"]},
        httpx.Response(200, json={"user_ids": {"ana@example.com": USER, "bo@example.com": OTHER_USER}}),
        {"ana@example.com": USER, "bo@example.com": OTHER_USER},
        id="invite several",
    ),
    pytest.param(
        lambda d: d.members.add_role(USER, ["viewer", "editor"]),
        ("POST", "/users/{user_id}/roles/add"),
        f"/users/{USER}/roles/add",
        {"roles": ["viewer", "editor"]},
        httpx.Response(204),
        None,
        id="add several roles",
    ),
    pytest.param(
        lambda d: d.members.remove_role(PRINCIPAL, ["viewer"]),
        ("POST", "/users/{user_id}/roles/remove"),
        f"/users/{USER}/roles/remove",
        {"roles": ["viewer"]},
        httpx.Response(204),
        None,
        id="remove several roles",
    ),
    pytest.param(
        lambda d: d.members.remove([PRINCIPAL, OTHER_USER]),
        ("POST", "/members/remove"),
        "/members/remove",
        {"user_ids": [USER, OTHER_USER]},
        httpx.Response(204),
        None,
        id="remove several members",
    ),
    pytest.param(
        lambda d: d.members.add_role(USER, "viewer"),
        ("PUT", "/users/{user_id}/roles/{role}"),
        f"/users/{USER}/roles/viewer",
        None,
        httpx.Response(204),
        None,
        id="add a role",
    ),
    pytest.param(
        lambda d: d.members.remove_role(USER, "viewer"),
        ("DELETE", "/users/{user_id}/roles/{role}"),
        f"/users/{USER}/roles/viewer",
        None,
        httpx.Response(204),
        None,
        id="remove a role",
    ),
    pytest.param(
        lambda d: d.members.remove(PRINCIPAL),
        ("DELETE", "/users/{user_id}/roles/{role}"),
        f"/users/{USER}/roles/member",
        None,
        httpx.Response(204),
        None,
        id="remove a member",
    ),
    pytest.param(
        lambda d: d.members.list(),
        ("GET", "/members"),
        "/members",
        None,
        httpx.Response(200, json={"members": [{"user_id": USER, "email": "ana@example.com", "roles": ["member", "viewer"]}]}),
        [Member(USER, "ana@example.com", frozenset({"member", "viewer"}))],
        id="list members",
    ),
    pytest.param(lambda d: d.logs.send(["paid"]), ("POST", "/logs"), "/logs", ..., httpx.Response(204), None, id="send log lines"),
    pytest.param(
        lambda d: d.credits.create(["api", "jobs"], capacity=100, refill=Steady(10, per=MINUTE), start=0),
        ("PUT", "/credits"),
        "/credits",
        {"names": ["api", "jobs"], "capacity": 100, "refill": {"mode": "steady", "amount": 10, "per": 60}, "start": 0},
        httpx.Response(204),
        None,
        id="create balances",
    ),
    pytest.param(
        lambda d: d.credits.take("api", 3, key="request-1"),
        ("POST", "/credits/take"),
        "/credits/take",
        {"amounts": {"api": 3}, "key": "request-1"},
        httpx.Response(200, json={"ok": True, "left": {"api": 47}, "retry_after": None}),
        Take(True, 47, None),
        id="take credits",
    ),
    pytest.param(
        lambda d: d.credits.give({"api": 2, "jobs": 1}),
        ("POST", "/credits/give"),
        "/credits/give",
        {"amounts": {"api": 2, "jobs": 1}},
        httpx.Response(200, json={"left": {"api": 49, "jobs": 100}}),
        None,
        id="give credits",
    ),
    pytest.param(
        lambda d: d.credits.charge(["api", "jobs"], 5, key="job-9"),
        ("POST", "/credits/charge"),
        "/credits/charge",
        {"amounts": {"api": 5, "jobs": 5}, "key": "job-9"},
        httpx.Response(200, json={"left": {"api": 44, "jobs": 95}}),
        None,
        id="charge credits",
    ),
    pytest.param(
        lambda d: d.credits.read(["api"]),
        ("POST", "/credits/read"),
        "/credits/read",
        {"names": ["api"]},
        httpx.Response(200, json={"balances": [BALANCE]}),
        [Balance("api", 44, 100, Steady(10, per=MINUTE))],
        id="read balances",
    ),
    pytest.param(
        lambda d: d.credits.list(prefix="a"),
        ("GET", "/credits"),
        "/credits",
        None,
        httpx.Response(200, json={"balances": [BALANCE], "next": None}),
        [Balance("api", 44, 100, Steady(10, per=MINUTE))],
        id="list balances",
    ),
    pytest.param(
        lambda d: d.credits.delete(["api", "jobs", "api"]),
        ("POST", "/credits/delete"),
        "/credits/delete",
        {"names": ["api", "jobs"]},
        httpx.Response(204),
        None,
        id="delete balances",
    ),
    pytest.param(
        lambda d: d.jobs.send("shop", "print-label", {"order": 7}, max_wait=3600, spend="labels:acme", key="order-7"),
        ("POST", "/jobs"),
        "/jobs",
        {"to": "shop", "name": "print-label", "payload": {"order": 7}, "max_wait": 3600, "spend": {"labels:acme": 1}, "key": "order-7"},
        httpx.Response(200, json={"ids": {"shop": "d1"}, "charged": {"labels:acme": 1}}),
        Sent("d1", {"labels:acme": 1}),
        id="send a job",
    ),
    pytest.param(
        lambda d: d.deliveries.get("d1"),
        ("GET", "/deliveries/{id}"),
        "/deliveries/d1",
        None,
        httpx.Response(200, json=DELIVERY),
        STATUS,
        id="read a delivery",
    ),
    pytest.param(
        lambda d: d.deliveries.get(["d1"]),
        ("POST", "/deliveries/read"),
        "/deliveries/read",
        {"ids": ["d1"]},
        httpx.Response(200, json={"deliveries": [DELIVERY]}),
        [STATUS],
        id="read deliveries",
    ),
    pytest.param(
        lambda d: collect(d.deliveries.list(status="delivered")),
        ("GET", "/deliveries"),
        "/deliveries",
        None,
        httpx.Response(200, json={"deliveries": [DELIVERY], "next": None}),
        [STATUS],
        id="list deliveries",
    ),
    pytest.param(
        lambda d: d.deliveries.cancel(["d1", "d2", "d1"]),
        ("POST", "/deliveries/cancel"),
        "/deliveries/cancel",
        {"ids": ["d1", "d2"]},
        httpx.Response(200, json={"cancelled": ["d2"]}),
        ["d2"],
        id="cancel deliveries",
    ),
    pytest.param(
        lambda d: d.events.publish("order-shipped", {"order": 7}, max_wait=3600, spend=("events:acme", 5), key="ship-7"),
        ("POST", "/events/{event}"),
        "/events/order-shipped",
        {"payload": {"order": 7}, "max_wait": 3600, "spend": {"events:acme": 5}, "key": "ship-7"},
        httpx.Response(200, json={"id": "p1", "copies": 1, "skipped": 1, "charged": {"events:acme": 5}}),
        Published("p1", 1, 1, {"events:acme": 5}),
        id="publish an event",
    ),
    pytest.param(
        lambda d: d.events.subscribe("shop.order-shipped", endpoint="orders"),
        ("PUT", "/subscriptions"),
        "/subscriptions",
        {"events": ["shop.order-shipped"], "endpoint": "orders"},
        httpx.Response(204),
        None,
        id="subscribe to an event, sent as a list of one",
    ),
    pytest.param(
        lambda d: d.events.unsubscribe(["shop.order-shipped", "crm.lead-won", "shop.order-shipped"]),
        ("POST", "/subscriptions/remove"),
        "/subscriptions/remove",
        {"events": ["shop.order-shipped", "crm.lead-won"]},
        httpx.Response(204),
        None,
        id="unsubscribe from events, each once",
    ),
    pytest.param(
        lambda d: d.events.subscriptions(),
        ("GET", "/subscriptions"),
        "/subscriptions",
        None,
        httpx.Response(200, json={"subscriptions": [{"event": "shop.order-shipped", "endpoint": "orders"}]}),
        [Subscription("shop.order-shipped", "orders")],
        id="list subscriptions",
    ),
]

OPERATOR_CALLS = [
    pytest.param(
        lambda o: o.issue_token("billing"),
        ("POST", "/registration-tokens"),
        "/registration-tokens",
        {"name": "billing"},
        httpx.Response(201, json={"token": "one-time", "expires_at": "2026-12-05T10:00:00Z"}),
        RegistrationToken("billing", "one-time", datetime(2026, 12, 5, 10, tzinfo=UTC)),
        id="issue a registration token",
    ),
    pytest.param(
        lambda o: o.disable("billing"),
        ("POST", "/apps/{app_id}/disable"),
        "/apps/billing/disable",
        None,
        httpx.Response(200, json={"enabled": False}),
        False,
        id="disable an app",
    ),
    pytest.param(
        lambda o: o.enable("billing"),
        ("POST", "/apps/{app_id}/enable"),
        "/apps/billing/enable",
        None,
        httpx.Response(200, json={"enabled": True}),
        True,
        id="enable an app",
    ),
    pytest.param(
        lambda o: o.renew_secret("billing"),
        ("POST", "/apps/{app_id}/secret"),
        "/apps/billing/secret",
        None,
        httpx.Response(200, json={"client_secret": "new-secret"}),
        "new-secret",
        id="renew a secret",
    ),
]

REGISTRATION = (("POST", "/apps"), "registration")


async def collect(items):
    return [item async for item in items]


def matches(template: str, path: str) -> bool:
    return re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", template), path) is not None


async def answered(call, target, server, route, path, answer):
    server.on(route[0], path, answer)
    result = await call(target)
    request = server.to_doorman()[-1]
    assert (request.method, request.path, matches(route[1], request.path)) == (route[0], path, True)
    return request, result


@pytest.mark.parametrize("call, route, path, body, answer, result", APP_CALLS)
async def test_an_app_call(doorman, server, call, route, path, body, answer, result):
    request, got = await answered(call, doorman, server, route, path, answer)
    assert got == result
    if body is not ...:
        assert (request.json if body is not None else request.body) == (body if body is not None else b"")
    if route != ("GET", "/health"):
        assert request.headers["authorization"] == "Bearer app-token-1"


@pytest.mark.parametrize("call, route, path, body, answer, result", OPERATOR_CALLS)
async def test_an_operator_call(operator, server, call, route, path, body, answer, result):
    request, got = await answered(call, operator, server, route, path, answer)
    assert got == result
    assert (request.json if body is not None else request.body) == (body if body is not None else b"")
    assert request.headers["authorization"] == "Bearer app-token-1"
    assert server.to_keycloak("/token")[0].form == {
        "grant_type": "password",
        "client_id": "doorman-operator",
        "username": "ops",
        "password": "operator-password-5678",
    }


async def test_registration_sends_the_definition_with_the_one_time_token(server, no_wait):
    doorman = Doorman(DEFINITION, doorman_url=DOORMAN, realm_url=REALM, transport=server.transport())
    server.on("POST", "/apps", httpx.Response(201, json={"client_id": "billing", "client_secret": "fresh"}))
    registration = await doorman.register("one-time")
    request = server.to_doorman()[-1]
    assert (request.json, request.headers["authorization"]) == (DEFINED, "Bearer one-time")
    assert (registration.client_id, registration.client_secret) == ("billing", "fresh")
    assert server.to_keycloak("/token") == []


def test_every_route_in_the_table_is_called_by_one_of_these_tests():
    """The server-side test checks the table against doorman's own routes; this one checks the SDK against the table."""
    called = {param.values[1] for param in (*APP_CALLS, *OPERATOR_CALLS)} | {REGISTRATION[0]}
    assert called == set(ROUTES)


def test_the_table_names_methods_that_exist():
    for method in ROUTES.values():
        owner, _, name = method.partition(".")
        assert callable(getattr(getattr(doorman_client, owner), name)), method


async def test_a_token_is_principal_or_user_id(doorman, server):
    await doorman.items.grant("invoice", "7", OTHER_USER, "viewer")
    assert server.to_doorman()[-1].path.endswith(f"/{OTHER_USER}/viewer")


async def test_verify_and_grant_together(doorman, server):
    user = await doorman.verify(a_token())
    await doorman.items.register("invoice", "8", owner=user, role="editor")
    assert [(r.method, r.path, r.json) for r in server.to_doorman()] == [
        ("POST", "/resources/invoice/register", {"ids": ["8"], "owner": USER, "role": "editor"}),
    ]
