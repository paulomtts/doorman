"""`doorman.credits`: one name answers for itself, a list or a mapping answers each, refills go and come back as given,
and nothing doorman would refuse for its size or shape is sent."""

import httpx
import pytest

from doorman_client import DAILY, HOUR, MINUTE, MONTHLY, WEEKLY, Balance, DoormanError, Never, Reset, Steady, Take


def shown(name, amount=10, capacity=10, refill=None):
    return {"name": name, "amount": amount, "capacity": capacity, "refill": refill or {"mode": "never", "amount": 0, "per": 0}}


async def test_one_name_answers_a_number_and_a_list_answers_each(doorman, server):
    server.on(
        "POST",
        "/credits/take",
        [
            httpx.Response(200, json={"ok": True, "left": {"api": 9}, "retry_after": None}),
            httpx.Response(200, json={"ok": False, "left": {"api": 9, "jobs": 0}, "retry_after": 30}),
            httpx.Response(200, json={"ok": True, "left": {"api": 7}, "retry_after": None}),
        ],
    )
    server.on(
        "POST",
        "/credits/read",
        [httpx.Response(200, json={"balances": [shown("api")]}), httpx.Response(200, json={"balances": [shown("api")]})],
    )
    assert await doorman.credits.take("api") == Take(True, 9, None)
    assert await doorman.credits.take(["api", "jobs"], 2) == Take(False, {"api": 9, "jobs": 0}, 30)
    assert await doorman.credits.take({"api": 2}) == Take(True, {"api": 7}, None)
    assert await doorman.credits.read("api") == Balance("api", 10, 10, Never())
    assert await doorman.credits.read(["api"]) == [Balance("api", 10, 10, Never())]
    assert [request.json for request in server.to_doorman()][:3] == [
        {"amounts": {"api": 1}},
        {"amounts": {"api": 2, "jobs": 2}},
        {"amounts": {"api": 2}},
    ]


@pytest.mark.parametrize(
    "call, path, body",
    [
        pytest.param(
            lambda d: d.credits.create("api", capacity=5),
            "/credits",
            {"names": ["api"], "capacity": 5, "refill": {"mode": "never"}},
            id="create",
        ),
        pytest.param(lambda d: d.credits.take("api"), "/credits/take", {"amounts": {"api": 1}}, id="take"),
        pytest.param(lambda d: d.credits.give("api", 2), "/credits/give", {"amounts": {"api": 2}}, id="give"),
        pytest.param(lambda d: d.credits.charge("api", 2), "/credits/charge", {"amounts": {"api": 2}}, id="charge"),
        pytest.param(lambda d: d.credits.read("api"), "/credits/read", {"names": ["api"]}, id="read"),
        pytest.param(lambda d: d.credits.delete("api"), "/credits/delete", {"names": ["api"]}, id="delete"),
    ],
)
async def test_a_name_is_text_never_a_list_of_its_characters(doorman, server, call, path, body):
    server.on("POST", "/credits/take", httpx.Response(200, json={"ok": True, "left": {"api": 0}, "retry_after": None}))
    server.on("POST", "/credits/give", httpx.Response(200, json={"left": {"api": 2}}))
    server.on("POST", "/credits/charge", httpx.Response(200, json={"left": {"api": -2}}))
    server.on("POST", "/credits/read", httpx.Response(200, json={"balances": [shown("api")]}))
    await call(doorman)
    assert [(request.path, request.json) for request in server.to_doorman()] == [(path, body)]


@pytest.mark.parametrize(
    "refill, sent",
    [
        pytest.param(Never(), {"mode": "never"}, id="never"),
        pytest.param(Steady(100, per=HOUR), {"mode": "steady", "amount": 100, "per": 3600}, id="steady"),
        pytest.param(Reset(DAILY), {"mode": "daily"}, id="daily"),
        pytest.param(Reset(WEEKLY), {"mode": "weekly"}, id="weekly"),
        pytest.param(Reset(MONTHLY), {"mode": "monthly"}, id="monthly"),
    ],
)
async def test_refill_modes_go_and_come_back_as_given(doorman, server, refill, sent):
    stored = {"mode": sent["mode"], "amount": sent.get("amount", 0), "per": sent.get("per", 0)}
    server.on("POST", "/credits/read", httpx.Response(200, json={"balances": [shown("api", 3, 200, stored)]}))
    await doorman.credits.create("api", capacity=200, refill=refill, start=3)
    assert server.to_doorman()[-1].json == {"names": ["api"], "capacity": 200, "refill": sent, "start": 3}
    assert await doorman.credits.read("api") == Balance("api", 3, 200, refill)


async def test_a_missing_balance_is_a_404_error_not_a_no(doorman, server):
    missing = httpx.Response(404, json={"detail": "No balance is named: api."})
    server.on("POST", "/credits/take", missing)
    server.on("POST", "/credits/read", missing)
    for call in (doorman.credits.take("api"), doorman.credits.read("api")):
        with pytest.raises(DoormanError, match="No balance is named: api.") as refused:
            await call
        assert refused.value.status == 404


async def test_a_refusal_in_doormans_words_whether_text_or_a_list_of_problems(doorman, server):
    problems = [{"loc": ["body", "amounts", "api"], "msg": "Input should be a valid integer", "type": "int_type"}]
    server.on("POST", "/credits/give", httpx.Response(422, json={"detail": problems}))
    server.on("PUT", "/credits", httpx.Response(422, json={"detail": "The capacity must be a whole number from 1 to 1000000000000."}))
    with pytest.raises(DoormanError, match="body.amounts.api: Input should be a valid integer"):
        await doorman.credits.give("api", 1)
    with pytest.raises(DoormanError, match="capacity must be a whole number"):
        await doorman.credits.create("api", capacity=10)


async def test_a_short_take_says_when_it_would_be_enough(doorman, server):
    server.on("POST", "/credits/take", httpx.Response(200, json={"ok": False, "left": {"api": 0}, "retry_after": 12}))
    taken = await doorman.credits.take("api", 5, key="request-1")
    assert (taken, bool(taken.ok)) == (Take(False, 0, 12), False)
    assert server.to_doorman()[-1].json == {"amounts": {"api": 5}, "key": "request-1"}


async def test_give_and_charge_take_a_mapping_or_an_amount_for_each_name(doorman, server):
    server.on("POST", "/credits/give", httpx.Response(200, json={"left": {"api": 3, "jobs": 1}}))
    server.on("POST", "/credits/charge", httpx.Response(200, json={"left": {"api": -4, "jobs": -4}}))
    assert await doorman.credits.give({"api": 3, "jobs": 1}, key="refund-7") is None
    assert await doorman.credits.charge(("api", "jobs", "api"), 4) is None
    assert [request.json for request in server.to_doorman()] == [
        {"amounts": {"api": 3, "jobs": 1}, "key": "refund-7"},
        {"amounts": {"api": 4, "jobs": 4}},
    ]


async def test_one_page_of_balances_by_prefix_and_after(doorman, server):
    page = {"balances": [shown("user:1"), shown("user:2", 4, 10, {"mode": "steady", "amount": 1, "per": 60})], "next": "user:2"}
    server.on("GET", "/credits", httpx.Response(200, json=page))
    listed = await doorman.credits.list(prefix="user:", after="user:0")
    assert listed == [Balance("user:1", 10, 10, Never()), Balance("user:2", 4, 10, Steady(1, per=MINUTE))]
    assert await doorman.credits.list() == listed
    sent = server.to_doorman()
    assert [(request.path, dict(httpx.QueryParams(request.query))) for request in sent] == [
        ("/credits", {"prefix": "user:", "after": "user:0"}),
        ("/credits", {}),
    ]


async def test_a_name_with_awkward_characters_is_sent_as_given(doorman, server):
    await doorman.credits.delete(["50%_off/a b", "é"])
    server.on("GET", "/credits", httpx.Response(200, json={"balances": [], "next": None}))
    await doorman.credits.list(prefix="50%_off/", after="&x=1")
    first, second = server.to_doorman()
    assert first.json == {"names": ["50%_off/a b", "é"]}
    assert (second.path, dict(httpx.QueryParams(second.query))) == ("/credits", {"prefix": "50%_off/", "after": "&x=1"})


@pytest.mark.parametrize(
    "call, words",
    [
        pytest.param(lambda d: d.credits.give("api"), "amount", id="give with no amount"),
        pytest.param(lambda d: d.credits.charge(["api", "jobs"]), "amount", id="charge with no amount"),
        pytest.param(lambda d: d.credits.give({"api": 1}, 2), "amount", id="a mapping and an amount"),
        pytest.param(lambda d: d.credits.take([f"n{n}" for n in range(101)]), "at most 100", id="take of 101"),
        pytest.param(lambda d: d.credits.charge({f"n{n}": 1 for n in range(101)}), "at most 100", id="charge of 101"),
        pytest.param(lambda d: d.credits.create([f"n{n}" for n in range(101)], capacity=1), "at most 100", id="create of 101"),
        pytest.param(lambda d: d.credits.read([f"n{n}" for n in range(101)]), "at most 100", id="read of 101"),
        pytest.param(lambda d: d.credits.delete([f"n{n}" for n in range(101)]), "at most 100", id="delete of 101"),
        pytest.param(lambda d: d.credits.read([b"api"]), "text", id="bytes in a list"),
        pytest.param(lambda d: d.credits.delete(7), "text", id="a name that is not text"),
        pytest.param(lambda d: d.credits.take({7: 1}), "text", id="a mapping's name that is not text"),
        pytest.param(lambda d: d.credits.create("api", capacity=5, refill="daily"), "refill", id="a refill that is not one"),
        pytest.param(lambda d: d.credits.create("api", capacity=5, refill=Reset("hourly")), "daily", id="an unknown reset"),
    ],
)
async def test_a_call_doorman_could_not_take_is_refused_before_anything_is_sent(doorman, server, call, words):
    with pytest.raises(ValueError, match=words):
        await call(doorman)
    assert server.sent == []


async def test_a_hundred_names_given_twice_are_one_hundred(doorman, server):
    names = [f"n{n}" for n in range(100)] * 2
    await doorman.credits.delete(names)
    assert server.to_doorman()[-1].json == {"names": names[:100]}


async def test_an_answer_missing_a_balance_named_is_an_error(doorman, server):
    server.on("POST", "/credits/take", httpx.Response(200, json={"ok": True, "left": {"api": 1}, "retry_after": None}))
    server.on(
        "POST", "/credits/read", httpx.Response(200, json={"balances": [shown("api", refill={"mode": "hourly", "amount": 0, "per": 0})]})
    )
    with pytest.raises(DoormanError, match="every balance"):
        await doorman.credits.take(["api", "jobs"])
    with pytest.raises(DoormanError, match="refill"):
        await doorman.credits.read("api")
