import json
import time

import httpx
import pytest
from conftest import OTHER_KEY, a_token

from doorman_client import Deliveries, Delivery, DeliveryStatus, DoormanError, Unauthenticated

PAYLOAD = {"order": "o-17", "lines": [1, 2, 3], "secret-ish": "card ending 4242"}
BODY = {"id": "d-1", "kind": "job", "sender": "shop", "name": "refund", "payload": PAYLOAD, "attempt": 2}


def a_callback(**changes) -> str:
    """A callback token as Keycloak issues it to `doorman-callbacks` for the app `billing`."""
    return a_token(**({"aud": "billing", "azp": "doorman-callbacks", "sub": "service-account", "resource_access": None} | changes))


def altered(token: str) -> str:
    """The last character changed in the bits that count: a 2048-bit signature's last character carries two bits and
    four that decoding drops, so only `A`, `Q`, `g` and `w` end one, and changing a dropped bit would change nothing."""
    return token[:-1] + ("Q" if token[-1] == "A" else "A")


def delivered(token: str | None = None, body: object = None) -> tuple[dict[str, str], bytes]:
    return {"Authorization": f"Bearer {token or a_callback()}"}, json.dumps(BODY if body is None else body).encode()


async def test_a_delivery_from_doorman_is_read(doorman):
    headers, body = delivered()
    delivery = await doorman.deliveries.verify(headers, body)
    assert isinstance(doorman.deliveries, Deliveries)
    assert delivery == Delivery(id="d-1", kind="job", sender="shop", name="refund", payload=PAYLOAD, attempt=2)


async def test_an_audience_listed_alone_is_this_app(doorman):
    headers, body = delivered(a_callback(aud=["billing"]))
    assert (await doorman.deliveries.verify(headers, body)).id == "d-1"


@pytest.mark.parametrize(
    "token",
    [
        pytest.param(a_callback(key=OTHER_KEY), id="signed with another key"),
        pytest.param(a_callback(iss="https://evil.example.com/realms/doorman"), id="from another issuer"),
        pytest.param(a_callback(exp=time.time() - 120), id="expired"),
        pytest.param(a_callback(exp=None), id="without an expiry"),
        pytest.param(a_callback(aud=["billing", "doorman-api"]), id="also for doorman"),
        pytest.param(a_callback(aud="reports"), id="for another app"),
        pytest.param(a_callback(aud=["billing", "billing"]), id="this app listed twice"),
        pytest.param(a_callback(aud=None), id="for nobody"),
        pytest.param(a_callback(aud={"billing": True}), id="an audience that is not text"),
        pytest.param(a_callback(azp="billing"), id="issued to the app itself"),
        pytest.param(a_callback(azp=None), id="issued to nobody named"),
        pytest.param(a_callback(typ="ID"), id="an ID token"),
        pytest.param(a_callback(typ=None), id="no type"),
        pytest.param(a_token(), id="a person's token for this app"),
        pytest.param(altered(a_callback()), id="altered in its last character"),
    ],
)
async def test_a_token_that_fails_any_of_the_six_checks_is_refused(doorman, token):
    headers, body = delivered(token)
    with pytest.raises(Unauthenticated) as refused:
        await doorman.deliveries.verify(headers, body)
    assert refused.value.status == 401


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({"authorization": "bearer {t}"}, id="lowercase name and scheme"),
        pytest.param({"AUTHORIZATION": "Bearer {t}"}, id="uppercase name"),
        pytest.param({"Content-Type": "application/json", "Authorization": "  Bearer   {t} "}, id="spaces around"),
        pytest.param("httpx", id="httpx.Headers"),
    ],
)
async def test_headers_as_frameworks_give_them(doorman, headers):
    token = a_callback()
    given = {name: value.format(t=token) for name, value in headers.items()} if isinstance(headers, dict) else None
    given = given or httpx.Headers({"Authorization": f"Bearer {token}"})
    assert (await doorman.deliveries.verify(given, json.dumps(BODY))).sender == "shop"
    assert (await doorman.deliveries.verify(given, json.dumps(BODY).encode())).sender == "shop"


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="no header"),
        pytest.param({"Authorization": "Basic x"}, id="another scheme"),
        pytest.param({"Authorization": "Bearer"}, id="no token"),
        pytest.param({"Authorization": "Bearer "}, id="an empty token"),
        pytest.param({"Authorization": "{t}"}, id="no scheme"),
        pytest.param({"Authorization": "Bearer {t} {t}"}, id="two tokens"),
        pytest.param({"Authorization": "Bearer {t}", "authorization": "Bearer {t}"}, id="the header twice"),
        pytest.param({"Authorization": None}, id="a value that is not text"),
        pytest.param({1: "Bearer {t}"}, id="a name that is not text"),
        pytest.param(None, id="no headers at all"),
        pytest.param(["Authorization", "Bearer {t}"], id="headers that are not a mapping"),
    ],
)
async def test_headers_without_one_bearer_token_are_refused(doorman, server, headers):
    token = a_callback()
    if isinstance(headers, dict):
        headers = {k: v.format(t=token) if isinstance(v, str) else v for k, v in headers.items()}
    with pytest.raises(Unauthenticated):
        await doorman.deliveries.verify(headers, json.dumps(BODY))
    assert server.to_keycloak("/certs") == []


@pytest.mark.parametrize(
    "body",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"\xff\xfe\x00", id="not text"),
        pytest.param("{not json", id="not JSON"),
        pytest.param("[1, 2]", id="a list"),
        pytest.param("null", id="null"),
        pytest.param("[" * 100_000 + "]" * 100_000, id="nested too deep"),
        pytest.param(json.dumps({key: value for key, value in BODY.items() if key != "payload"}), id="no payload"),
        pytest.param(json.dumps({key: value for key, value in BODY.items() if key != "id"}), id="no ID"),
        pytest.param(json.dumps(BODY | {"id": 7}), id="an ID that is not text"),
        pytest.param(json.dumps(BODY | {"kind": None}), id="a kind that is not text"),
        pytest.param(json.dumps(BODY | {"kind": "order"}), id="a kind doorman never sends"),
        pytest.param(json.dumps(BODY | {"sender": ["shop"]}), id="a sender that is not text"),
        pytest.param(json.dumps(BODY | {"name": {}}), id="a name that is not text"),
        pytest.param(json.dumps(BODY | {"attempt": "2"}), id="an attempt that is not a number"),
        pytest.param(json.dumps(BODY | {"attempt": True}), id="an attempt that is a boolean"),
        pytest.param(json.dumps(BODY | {"attempt": 1.5}), id="an attempt that is not whole"),
        pytest.param(None, id="no body"),
        pytest.param(12, id="a body that is neither text nor bytes"),
    ],
)
async def test_a_body_that_is_not_a_delivery_is_refused(doorman, body):
    headers, _ = delivered()
    with pytest.raises(Unauthenticated):
        await doorman.deliveries.verify(headers, body)


async def test_a_payload_may_be_any_json_value(doorman):
    for payload in (None, 0, "text", [1, "two"], {"deep": {"er": [None]}}):
        headers, body = delivered(body=BODY | {"payload": payload})
        assert (await doorman.deliveries.verify(headers, body)).payload == payload


def chain(error: BaseException | None) -> list[BaseException]:
    seen: list[BaseException] = []
    while error is not None and error not in seen:
        seen.append(error)
        error = error.__cause__ or error.__context__
    return seen


@pytest.mark.parametrize(
    "token, body",
    [
        pytest.param(a_callback(aud="reports"), json.dumps(BODY), id="a token for another app"),
        pytest.param(altered(a_callback()), json.dumps(BODY), id="a forged token"),
        pytest.param(a_callback(), json.dumps(BODY)[:-1], id="a broken body"),
        pytest.param(a_callback(), json.dumps(BODY | {"attempt": "card ending 4242"}), id="a wrong field"),
    ],
)
async def test_no_token_or_payload_shows_in_the_error_or_the_repr(doorman, token, body):
    headers = {"Authorization": f"Bearer {token}"}
    with pytest.raises(Unauthenticated) as refused:
        await doorman.deliveries.verify(headers, body)
    shown = " ".join(f"{error!s} {error!r} {getattr(error, 'doc', '')} {error.args!r}" for error in chain(refused.value))
    assert (token in shown, "4242" in shown, token.split(".")[1] in shown) == (False, False, False)
    delivery = await doorman.deliveries.verify(*delivered())
    assert ("4242" in repr(delivery), "4242" in str(delivery), "d-1" in repr(delivery)) == (False, False, True)


def status_row(id: str, status: str = "pending", **changes) -> dict:
    row = {"id": id, "kind": "job", "to": "shop", "name": "refund", "status": status, "attempts": 0, "http_status": None}
    return row | {"publication": None} | changes


async def test_list_walks_every_page(doorman, server):
    server.on(
        "GET",
        "/deliveries",
        [
            httpx.Response(200, json={"deliveries": [status_row("d1"), status_row("d2")], "next": "d2"}),
            httpx.Response(200, json={"deliveries": [], "next": "d3"}),
            httpx.Response(200, json={"deliveries": [status_row("d4", "failed", attempts=6, http_status=500)], "next": None}),
        ],
    )
    found = [delivery async for delivery in doorman.deliveries.list(status="failed", publication="p1")]
    assert found == [
        DeliveryStatus("d1", "job", "shop", "refund", "pending", 0, None, None),
        DeliveryStatus("d2", "job", "shop", "refund", "pending", 0, None, None),
        DeliveryStatus("d4", "job", "shop", "refund", "failed", 6, 500, None),
    ]
    assert [request.query for request in server.to_doorman()] == [
        "status=failed&publication=p1",
        "status=failed&publication=p1&after=d2",
        "status=failed&publication=p1&after=d3",
    ]


async def test_a_listing_that_gives_the_same_page_twice_stops(doorman, server):
    server.on("GET", "/deliveries", httpx.Response(200, json={"deliveries": [status_row("d1")], "next": "d1"}))
    with pytest.raises(DoormanError):
        [delivery async for delivery in doorman.deliveries.list()]
    assert len(server.to_doorman()) == 2


async def test_one_id_answers_one_delivery_and_a_list_answers_each_in_order(doorman, server):
    event = status_row("d2", "delivered", kind="event", attempts=1, http_status=204, publication="p1")
    server.on("GET", "/deliveries/d1", httpx.Response(200, json=status_row("d1")))
    server.on("POST", "/deliveries/read", httpx.Response(200, json={"deliveries": [event, status_row("d1")]}))
    assert await doorman.deliveries.get("d1") == DeliveryStatus("d1", "job", "shop", "refund", "pending", 0, None, None)
    assert await doorman.deliveries.get(("d2", "d1", "d2")) == [
        DeliveryStatus("d2", "event", "shop", "refund", "delivered", 1, 204, "p1"),
        DeliveryStatus("d1", "job", "shop", "refund", "pending", 0, None, None),
    ]
    assert server.to_doorman()[-1].json == {"ids": ["d2", "d1"]}


async def test_a_delivery_that_is_not_the_apps_is_a_404(doorman, server):
    server.on("GET", "/deliveries/d9", httpx.Response(404, json={"detail": "No such delivery."}))
    with pytest.raises(DoormanError) as missing:
        await doorman.deliveries.get("d9")
    assert (missing.value.status, missing.value.detail) == (404, "No such delivery.")


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"deliveries": [status_row("d2")]}, id="another delivery"),
        pytest.param({"deliveries": []}, id="none"),
        pytest.param({"deliveries": [status_row("d1", attempts="1")]}, id="a count that is not a number"),
        pytest.param({"deliveries": [{"id": "d1"}]}, id="fields missing"),
        pytest.param({"deliveries": "d1"}, id="not a list"),
    ],
)
async def test_an_answer_that_is_not_the_deliveries_named_is_an_error(doorman, server, answer):
    server.on("POST", "/deliveries/read", httpx.Response(200, json=answer))
    with pytest.raises(DoormanError):
        await doorman.deliveries.get(["d1"])


async def test_cancel_answers_the_ids_cancelled(doorman, server):
    server.on("POST", "/deliveries/cancel", [httpx.Response(200, json={"cancelled": ["d1"]}), httpx.Response(200, json={"cancelled": []})])
    assert await doorman.deliveries.cancel("d1") == ["d1"]
    assert await doorman.deliveries.cancel(["d1", "d2"]) == []
    assert [request.json for request in server.to_doorman()] == [{"ids": ["d1"]}, {"ids": ["d1", "d2"]}]


@pytest.mark.parametrize(
    "call, words",
    [
        pytest.param(lambda d: d.deliveries.get("a/b"), "one path segment", id="an ID with a slash"),
        pytest.param(lambda d: d.deliveries.get([]), "Name 1 to 100", id="no IDs"),
        pytest.param(lambda d: d.deliveries.get([f"d{i}" for i in range(101)]), "Name 1 to 100", id="more than a hundred"),
        pytest.param(lambda d: d.deliveries.cancel(["d1", 7]), "ID as text", id="an ID that is not text"),
        pytest.param(lambda d: d.deliveries.cancel(b"d1"), "ID as text", id="IDs as bytes"),
    ],
)
async def test_ids_doorman_would_refuse_are_not_sent(doorman, server, call, words):
    with pytest.raises(ValueError, match=words):
        await call(doorman)
    assert server.to_doorman() == []
