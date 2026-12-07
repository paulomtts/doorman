"""`doorman.jobs` and `doorman.events`: one target answers one ID and a list answers each, `spend` is written three ways,
the payload goes as the JSON value it is, a short balance says when to come back, a publish answers counts, and events
are subscribed to as a list."""

import httpx
import pytest

from doorman_client import DoormanError, Published, Sent, Subscription


def sent(ids, charged=None):
    return httpx.Response(200, json={"ids": ids, "charged": charged or {}})


async def test_one_target_answers_one_id_and_a_list_answers_each(doorman, server):
    server.on(
        "POST",
        "/jobs",
        [
            sent({"shop": "d1"}),
            sent({"crm": "d3", "shop": "d2"}),
            sent({"shop": "d4"}),
        ],
    )
    assert await doorman.jobs.send("shop", "print-label") == Sent("d1", {})
    assert await doorman.jobs.send(["shop", "crm", "shop"], "print-label") == Sent(["d2", "d3"], {})
    assert await doorman.jobs.send(["shop"], "print-label") == Sent(["d4"], {})
    assert [request.json["to"] for request in server.to_doorman()] == ["shop", ["shop", "crm"], ["shop"]]


@pytest.mark.parametrize(
    "spend, sent_as",
    [
        pytest.param("labels:acme", {"labels:acme": 1}, id="a name spends one"),
        pytest.param(("events:acme", 5), {"events:acme": 5}, id="a name and an amount"),
        pytest.param({"labels:acme": 2, "events:acme": 5}, {"labels:acme": 2, "events:acme": 5}, id="a mapping"),
        pytest.param(["labels:acme", ("events:acme", 5)], {"labels:acme": 1, "events:acme": 5}, id="a list of both"),
        pytest.param(("labels:acme", "events:acme"), {"labels:acme": 1, "events:acme": 1}, id="a tuple of two names"),
        pytest.param(["labels:acme", "labels:acme"], {"labels:acme": 1}, id="a name twice spends once, as credits.take takes it"),
        pytest.param([("labels:acme", 3), ("labels:acme", 3)], {"labels:acme": 3}, id="a pair twice spends once"),
    ],
)
async def test_spend_is_written_three_ways(doorman, server, spend, sent_as):
    server.on("POST", "/jobs", sent({"shop": "d1"}, sent_as))
    answer = await doorman.jobs.send("shop", "print-label", spend=spend)
    assert server.to_doorman()[-1].json["spend"] == sent_as
    assert answer.charged == sent_as


async def test_what_is_not_given_is_not_sent_and_a_missing_payload_is_null(doorman, server):
    server.on("POST", "/jobs", sent({"shop": "d1"}))
    await doorman.jobs.send("shop", "print-label")
    assert server.to_doorman()[-1].json == {"to": "shop", "name": "print-label", "payload": None}


async def test_a_payload_goes_as_the_json_value_it_is(doorman, server):
    server.on("POST", "/jobs", sent({"shop": "d1"}))
    payload = {"text": "ação ✓ 😀", "items": [1, 2.5, None, True], "nested": {"a": []}}
    await doorman.jobs.send("shop", "print-label", payload)
    request = server.to_doorman()[-1]
    assert request.json["payload"] == payload
    assert "ação ✓ 😀".encode() in request.body


async def test_a_402_carries_retry_after(doorman, server):
    server.on(
        "POST",
        "/jobs",
        [
            httpx.Response(402, json={"detail": "A balance to spend from is short."}, headers={"Retry-After": "30"}),
            httpx.Response(402, json={"detail": "A balance to spend from is short."}),
        ],
    )
    with pytest.raises(DoormanError) as waits:
        await doorman.jobs.send("shop", "print-label", spend="labels:acme")
    with pytest.raises(DoormanError) as never:
        await doorman.jobs.send("shop", "print-label", spend="labels:acme")
    assert (waits.value.status, waits.value.detail, waits.value.retry_after) == (402, "A balance to spend from is short.", 30)
    assert (never.value.status, never.value.retry_after) == (402, None)


@pytest.mark.parametrize(
    "status, detail",
    [
        pytest.param(404, "No such app, or it does not accept this from you.", id="no such app"),
        pytest.param(413, "A payload is at most 64 KiB (65,536 bytes) once encoded.", id="too large"),
        pytest.param(429, "The receiver has 10,000 deliveries waiting, or 1,000 from this sender.", id="full"),
        pytest.param(422, [{"loc": ["body", "max_wait"], "msg": "Input should be a valid integer", "type": "int_type"}], id="a list"),
    ],
)
async def test_a_refusal_is_a_doorman_error(doorman, server, status, detail):
    server.on("POST", "/jobs", httpx.Response(status, json={"detail": detail}))
    with pytest.raises(DoormanError) as refused:
        await doorman.jobs.send("shop", "print-label", "secret-payload")
    assert refused.value.status == status
    assert "secret-payload" not in f"{refused.value} {refused.value!r}"


async def test_an_answer_that_misses_a_target_is_an_error(doorman, server):
    server.on("POST", "/jobs", sent({"shop": "d1"}))
    with pytest.raises(DoormanError):
        await doorman.jobs.send(["shop", "crm"], "print-label")


async def test_a_key_replayed_for_other_apps_says_so(doorman, server):
    """doorman answers a key seen within the day with the first send's answer, which names the first send's apps."""
    server.on("POST", "/jobs", sent({"shop": "d1"}))
    with pytest.raises(DoormanError, match="already used within the last day for a send to other apps"):
        await doorman.jobs.send("crm", "print-label", key="label:7")


@pytest.mark.parametrize(
    "call, words",
    [
        pytest.param(lambda d: d.jobs.send([], "print-label"), "Send to 1 to 100 apps", id="no target"),
        pytest.param(
            lambda d: d.jobs.send([f"app-{i}" for i in range(101)], "print-label"),
            "Send to 1 to 100 apps",
            id="more than a hundred targets",
        ),
        pytest.param(lambda d: d.jobs.send(["shop", 7], "print-label"), "each app as text", id="a target that is not text"),
        pytest.param(lambda d: d.jobs.send(b"shop", "print-label"), "app as text", id="a target as bytes"),
        pytest.param(lambda d: d.jobs.send("shop", 7), "name as text", id="a name that is not text"),
        pytest.param(lambda d: d.jobs.send("shop", "print-label", spend=7), "as a list", id="spend as a number"),
        pytest.param(lambda d: d.jobs.send("shop", "print-label", spend=("labels", True)), "whole numbers", id="an amount as a bool"),
        pytest.param(lambda d: d.jobs.send("shop", "print-label", spend={"labels": "1"}), "whole numbers", id="an amount as text"),
        pytest.param(lambda d: d.jobs.send("shop", "print-label", spend={7: 1}), "named as text", id="a balance's name that is not text"),
        pytest.param(
            lambda d: d.jobs.send("shop", "print-label", spend=["labels", ("labels", 5)]), "two amounts", id="one balance, two amounts"
        ),
        pytest.param(lambda d: d.jobs.send("shop", "print-label", spend=[("labels", 1, 2)]), "its name and an amount", id="a triple"),
        pytest.param(lambda d: d.jobs.send("shop", "print-label", float("nan")), "JSON value", id="a payload that is not JSON"),
    ],
)
async def test_what_doorman_would_refuse_for_its_shape_is_not_sent(doorman, server, call, words):
    with pytest.raises(ValueError, match=words):
        await call(doorman)
    assert server.to_doorman() == []


def test_a_sent_job_shows_no_payload():
    assert repr(Sent("d1", {})) == "Sent(id='d1', charged={})"


def published(copies=1, skipped=0, charged=None):
    return httpx.Response(200, json={"id": "p1", "copies": copies, "skipped": skipped, "charged": charged or {}})


async def test_a_publish_answers_how_many_copies_and_skips_and_never_who(doorman, server):
    server.on("POST", "/events/order-shipped", published(1, 1))
    assert await doorman.events.publish("order-shipped", {"order": 7}) == Published("p1", 1, 1, {})
    assert server.to_doorman()[-1].json == {"payload": {"order": 7}}


async def test_a_publish_sends_what_is_given_and_null_for_no_payload(doorman, server):
    server.on("POST", "/events/order-shipped", published(charged={"events:acme": 2}))
    answer = await doorman.events.publish("order-shipped", spend={"events:acme": 2}, max_wait=60, key="k")
    assert server.to_doorman()[-1].json == {"payload": None, "max_wait": 60, "spend": {"events:acme": 2}, "key": "k"}
    assert answer.charged == {"events:acme": 2}


async def test_a_published_payload_keeps_its_letters(doorman, server):
    server.on("POST", "/events/order-shipped", published())
    await doorman.events.publish("order-shipped", {"text": "ação ✓ 😀"})
    assert "ação ✓ 😀".encode() in server.to_doorman()[-1].body


async def test_an_event_s_name_is_one_path_segment(doorman, server):
    server.on("POST", "/events/order%20shipped%3F", published())
    await doorman.events.publish("order shipped?")
    assert server.to_doorman()[-1].path == "/events/order%20shipped%3F"


@pytest.mark.parametrize(
    "event, endpoint, sent",
    [
        pytest.param("shop.order-shipped", "orders", ["shop.order-shipped"], id="one event is a list of one"),
        pytest.param(("shop.a", "crm.b", "shop.a"), "orders", ["shop.a", "crm.b"], id="a list, each once in order"),
        pytest.param(iter(["shop.a"]), "orders", ["shop.a"], id="any iterable"),
    ],
)
async def test_events_are_subscribed_to_as_a_list(doorman, server, event, endpoint, sent):
    server.on("PUT", "/subscriptions", httpx.Response(204))
    assert await doorman.events.subscribe(event, endpoint=endpoint) is None
    assert server.to_doorman()[-1].json == {"events": sent, "endpoint": endpoint}


async def test_an_unsubscribe_of_one_event_is_a_list_of_one(doorman, server):
    server.on("POST", "/subscriptions/remove", httpx.Response(204))
    assert await doorman.events.unsubscribe("shop.order-shipped") is None
    assert server.to_doorman()[-1].json == {"events": ["shop.order-shipped"]}


async def test_subscriptions_are_read_in_the_order_given(doorman, server):
    rows = [{"event": "crm.lead-won", "endpoint": "leads"}, {"event": "shop.order-shipped", "endpoint": "orders"}]
    server.on("GET", "/subscriptions", httpx.Response(200, json={"subscriptions": rows}))
    assert await doorman.events.subscriptions() == [Subscription("crm.lead-won", "leads"), Subscription("shop.order-shipped", "orders")]


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"id": "p1", "copies": 1, "skipped": 0}, id="no charged"),
        pytest.param({"id": 7, "copies": 1, "skipped": 0, "charged": {}}, id="an ID that is not text"),
        pytest.param({"id": "p1", "copies": "1", "skipped": 0, "charged": {}}, id="copies as text"),
        pytest.param({"id": "p1", "copies": 1, "skipped": True, "charged": {}}, id="skipped as a bool"),
    ],
)
async def test_a_publish_answer_that_is_not_one_is_an_error(doorman, server, answer):
    server.on("POST", "/events/order-shipped", httpx.Response(200, json=answer))
    with pytest.raises(DoormanError):
        await doorman.events.publish("order-shipped")


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({}, id="no list"),
        pytest.param({"subscriptions": [{"event": "shop.a"}]}, id="no endpoint"),
        pytest.param({"subscriptions": [{"event": 7, "endpoint": "orders"}]}, id="an event that is not text"),
        pytest.param({"subscriptions": ["shop.a"]}, id="a row that is not an object"),
    ],
)
async def test_a_subscriptions_answer_that_is_not_one_is_an_error(doorman, server, answer):
    server.on("GET", "/subscriptions", httpx.Response(200, json=answer))
    with pytest.raises(DoormanError):
        await doorman.events.subscriptions()


@pytest.mark.parametrize(
    "status, detail",
    [
        pytest.param(402, "A balance to spend from is short.", id="short"),
        pytest.param(413, "A payload is at most 64 KiB (65,536 bytes) once encoded.", id="too large"),
        pytest.param(422, "The app's definition does not publish this event.", id="not published"),
    ],
)
async def test_a_publish_refusal_is_a_doorman_error_without_the_payload(doorman, server, status, detail):
    server.on("POST", "/events/order-shipped", httpx.Response(status, json={"detail": detail}))
    with pytest.raises(DoormanError) as refused:
        await doorman.events.publish("order-shipped", "secret-payload")
    assert (refused.value.status, refused.value.detail) == (status, detail)
    assert "secret-payload" not in f"{refused.value} {refused.value!r}"


async def test_a_subscribe_to_an_event_not_to_be_heard_is_a_404(doorman, server):
    detail = "No such event, or its publisher does not let this app hear it."
    server.on("PUT", "/subscriptions", httpx.Response(404, json={"detail": detail}))
    with pytest.raises(DoormanError) as refused:
        await doorman.events.subscribe("crm.lead-won", endpoint="orders")
    assert (refused.value.status, refused.value.detail) == (404, detail)


@pytest.mark.parametrize(
    "call, words",
    [
        pytest.param(lambda d: d.events.publish("a/b"), "one path segment", id="an event with a slash"),
        pytest.param(lambda d: d.events.publish(".."), "one path segment", id="an event that is dot-dot"),
        pytest.param(lambda d: d.events.publish(7), "one path segment", id="an event that is not text"),
        pytest.param(lambda d: d.events.publish("e", float("nan")), "JSON value", id="a payload that is not JSON"),
        pytest.param(lambda d: d.events.publish("e", spend={"events": "1"}), "whole numbers", id="an amount as text"),
        pytest.param(lambda d: d.events.subscribe([], endpoint="orders"), "1 to 100 events", id="no event"),
        pytest.param(
            lambda d: d.events.subscribe([f"shop.e{i}" for i in range(101)], endpoint="orders"), "1 to 100 events", id="101 events"
        ),
        pytest.param(lambda d: d.events.subscribe(["shop.a", 7], endpoint="orders"), "each event as text", id="an event not text"),
        pytest.param(lambda d: d.events.subscribe(b"shop.a", endpoint="orders"), "event as text", id="an event as bytes"),
        pytest.param(lambda d: d.events.subscribe("shop.a", endpoint=7), "endpoint", id="an endpoint not text"),
        pytest.param(lambda d: d.events.unsubscribe([]), "1 to 100 events", id="unsubscribe from no event"),
        pytest.param(lambda d: d.events.unsubscribe({"shop.a": 1}), "event as text", id="unsubscribe given a mapping"),
    ],
)
async def test_what_doorman_would_refuse_for_its_shape_is_not_published_or_subscribed(doorman, server, call, words):
    with pytest.raises(ValueError, match=words):
        await call(doorman)
    assert server.to_doorman() == []


def test_a_publication_and_a_subscription_show_their_fields():
    assert repr(Published("p1", 1, 0, {})) == "Published(id='p1', copies=1, skipped=0, charged={})"
    assert repr(Subscription("shop.a", "orders")) == "Subscription(event='shop.a', endpoint='orders')"
