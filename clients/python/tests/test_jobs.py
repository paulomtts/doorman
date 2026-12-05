"""`doorman.jobs`: one target answers one ID and a list answers each, `spend` is written three ways, the payload goes as
the JSON value it is, and a short balance says when to come back."""

import httpx
import pytest

from doorman_client import DoormanError, Sent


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
