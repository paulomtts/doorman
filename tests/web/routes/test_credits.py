from unittest.mock import Mock

import pytest

from app.kernel.refill import DAILY, MONTHLY, STEADY, WEEKLY, Refill
from app.modules.apps.contract import Limited, Passed
from app.modules.credits.contract import (
    Balance,
    BalancesListed,
    BalancesRead,
    ChargeCredits,
    Charged,
    CreateBalances,
    Created,
    DeleteBalances,
    Deleted,
    Full,
    GiveCredits,
    Given,
    ListBalances,
    Missing,
    NewBalances,
    ReadBalances,
    Rejected,
    Short,
    TakeCredits,
    Taken,
    Unreachable,
)

UNAVAILABLE = {"detail": "A dependency is unavailable."}
FULL = "An app may hold 1,000,000 balances at most."
MISSING = {"detail": "No balance is named: ai, gpu."}
HOURLY = Refill(STEADY, 100, 3600)
AI = Balance("ai", 7, 10, HOURLY)
GPU = Balance("gpu", -2, 5, Refill())
SHOWN_AI = {"name": "ai", "amount": 7, "capacity": 10, "refill": {"mode": "steady", "amount": 100, "per": 3600}}
SHOWN_GPU = {"name": "gpu", "amount": -2, "capacity": 5, "refill": {"mode": "never", "amount": 0, "per": 0}}

CREATE = {"names": ["ai"], "capacity": 10}
MOVE = {"amounts": {"ai": 3}}
NAMES = {"names": ["ai"]}


def steady(**changed):
    """A create body whose steady refill has one value changed."""
    return CREATE | {"refill": {"mode": "steady", "amount": 100, "per": 3600} | changed}


def shown(page):
    return page.json() if page.content else ""


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(Created(), "", id="created"),
        pytest.param(Rejected("The capacity must be a whole number."), {"detail": "The capacity must be a whole number."}, id="rejected"),
        pytest.param(Full(FULL), {"detail": FULL}, id="the app holds as many balances as it may"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_creating(client, result, expected):
    assert shown(client(credits=Mock(create=Mock(return_value=result))).put("/credits", json=CREATE)) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(Taken({"ai": 7}), {"ok": True, "left": {"ai": 7}, "retry_after": None}, id="taken"),
        pytest.param(Short({"ai": 2}, None), {"ok": False, "left": {"ai": 2}, "retry_after": None}, id="short for good"),
        pytest.param(Missing(("ai", "gpu")), MISSING, id="a balance that does not exist"),
        pytest.param(
            Rejected("A take is more than the capacity of: ai."), {"detail": "A take is more than the capacity of: ai."}, id="rejected"
        ),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_taking(client, result, expected):
    assert shown(client(credits=Mock(take=Mock(return_value=result))).post("/credits/take", json=MOVE)) == expected


def test_a_short_take_is_an_answer_not_an_error(client):
    page = client(credits=Mock(take=Mock(return_value=Short({"ai": 2}, 108)))).post("/credits/take", json=MOVE)
    assert shown(page) == {"ok": False, "left": {"ai": 2}, "retry_after": 108}


@pytest.mark.parametrize(
    "path, name, result, expected",
    [
        pytest.param("/credits/give", "give", Given({"ai": 10}), {"left": {"ai": 10}}, id="given"),
        pytest.param("/credits/give", "give", Missing(("ai", "gpu")), MISSING, id="giving to a balance that does not exist"),
        pytest.param("/credits/give", "give", Rejected("No."), {"detail": "No."}, id="giving rejected"),
        pytest.param("/credits/give", "give", Unreachable(), UNAVAILABLE, id="giving while the database is down"),
        pytest.param("/credits/charge", "charge", Charged({"ai": -30}), {"left": {"ai": -30}}, id="charged"),
        pytest.param("/credits/charge", "charge", Missing(("ai", "gpu")), MISSING, id="charging a balance that does not exist"),
        pytest.param("/credits/charge", "charge", Rejected("No."), {"detail": "No."}, id="charging rejected"),
        pytest.param("/credits/charge", "charge", Unreachable(), UNAVAILABLE, id="charging while the database is down"),
    ],
)
def test_giving_and_charging(client, path, name, result, expected):
    assert shown(client(credits=Mock(**{f"{name}.return_value": result})).post(path, json=MOVE)) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(BalancesRead((AI, GPU)), {"balances": [SHOWN_AI, SHOWN_GPU]}, id="read as of now"),
        pytest.param(Missing(("ai", "gpu")), MISSING, id="a balance that does not exist"),
        pytest.param(Rejected("No."), {"detail": "No."}, id="rejected"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_reading(client, result, expected):
    assert shown(client(credits=Mock(read=Mock(return_value=result))).post("/credits/read", json=NAMES)) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(BalancesListed((AI, GPU), "gpu"), {"balances": [SHOWN_AI, SHOWN_GPU], "next": "gpu"}, id="a page with more after it"),
        pytest.param(BalancesListed((), None), {"balances": [], "next": None}, id="the last page"),
        pytest.param(Rejected("No."), {"detail": "No."}, id="rejected"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_listing(client, result, expected):
    assert shown(client(credits=Mock(list=Mock(return_value=result))).get("/credits")) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(Deleted(), "", id="deleted"),
        pytest.param(Rejected("No."), {"detail": "No."}, id="rejected"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_deleting(client, result, expected):
    assert shown(client(credits=Mock(delete=Mock(return_value=result))).post("/credits/delete", json=NAMES)) == expected


ANSWERS = {
    "create": Created(),
    "take": Taken({}),
    "give": Given({}),
    "charge": Charged({}),
    "read": BalancesRead(()),
    "list": BalancesListed((), None),
    "delete": Deleted(),
}


@pytest.mark.parametrize(
    "method, path, body, name, command",
    [
        pytest.param(
            "put", "/credits", CREATE, "create", CreateBalances("billing", NewBalances(("ai",), 10, Refill())), id="no refill is never"
        ),
        pytest.param(
            "put",
            "/credits",
            {"names": ["ai", "gpu"], "capacity": 100, "refill": {"mode": "steady", "amount": 100, "per": 3600}, "start": 3},
            "create",
            CreateBalances("billing", NewBalances(("ai", "gpu"), 100, HOURLY, 3)),
            id="a steady refill and a start",
        ),
        pytest.param(
            "put",
            "/credits",
            CREATE | {"refill": {"mode": "never"}},
            "create",
            CreateBalances("billing", NewBalances(("ai",), 10, Refill())),
            id="never",
        ),
        pytest.param(
            "put",
            "/credits",
            CREATE | {"refill": {"mode": "daily", "amount": 5, "per": 9}},
            "create",
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(DAILY, 0, 0))),
            id="a reset is sent with no amount and no period",
        ),
        pytest.param(
            "put",
            "/credits",
            CREATE | {"refill": {"amount": 5}},
            "create",
            CreateBalances("billing", NewBalances(("ai",), 10, Refill())),
            id="a refill without a mode is never",
        ),
        pytest.param(
            "put",
            "/credits",
            CREATE | {"refill": {"mode": "weekly"}},
            "create",
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(WEEKLY, 0, 0))),
            id="weekly",
        ),
        pytest.param(
            "put",
            "/credits",
            CREATE | {"refill": {"mode": "monthly"}},
            "create",
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(MONTHLY, 0, 0))),
            id="monthly",
        ),
        pytest.param(
            "put",
            "/credits",
            CREATE | {"refill": {"mode": "hourly", "amount": 5}},
            "create",
            CreateBalances("billing", NewBalances(("ai",), 10, Refill("hourly", 0, 0))),
            id="an unknown mode is left for the module to refuse",
        ),
        pytest.param(
            "put",
            "/credits",
            CREATE | {"refill": {"mode": "steady"}},
            "create",
            CreateBalances("billing", NewBalances(("ai",), 10, Refill(STEADY, 0, 0))),
            id="a steady refill without its amount is left for the module to refuse",
        ),
        pytest.param(
            "post",
            "/credits/take",
            {"amounts": {"ai": 3, "gpu": 1}, "key": "job-7"},
            "take",
            TakeCredits("billing", {"ai": 3, "gpu": 1}, "job-7"),
            id="a take",
        ),
        pytest.param("post", "/credits/take", MOVE, "take", TakeCredits("billing", {"ai": 3}), id="a take without a key"),
        pytest.param("post", "/credits/give", MOVE | {"key": "k"}, "give", GiveCredits("billing", {"ai": 3}, "k"), id="a give"),
        pytest.param("post", "/credits/charge", MOVE, "charge", ChargeCredits("billing", {"ai": 3}), id="a charge"),
        pytest.param("post", "/credits/read", {"names": ["ai", "gpu"]}, "read", ReadBalances("billing", ("ai", "gpu")), id="a read"),
        pytest.param("get", "/credits?prefix=a&after=ai", None, "list", ListBalances("billing", "a", "ai"), id="a page after a name"),
        pytest.param("get", "/credits", None, "list", ListBalances("billing", "", None), id="the first page"),
        pytest.param(
            "post", "/credits/delete", {"names": ["ai", "gpu"]}, "delete", DeleteBalances("billing", ("ai", "gpu")), id="a delete"
        ),
    ],
)
def test_a_request_becomes_exactly_that_command(client, method, path, body, name, command):
    credits = Mock(**{f"{name}.return_value": ANSWERS[name]})
    client(credits=credits).request(method.upper(), path, json=body)
    getattr(credits, name).assert_called_once_with(command)


@pytest.mark.parametrize(
    "method, path, body",
    [
        pytest.param("post", "/credits/take", {"amounts": ["ai"]}, id="amounts given as a list"),
        pytest.param("post", "/credits/take", {"amounts": "ai"}, id="amounts given as text"),
        pytest.param("post", "/credits/give", {"amounts": 3}, id="amounts given as a number"),
        pytest.param("post", "/credits/charge", {"amounts": None}, id="amounts given as null"),
        pytest.param("post", "/credits/take", {}, id="no amounts"),
        pytest.param("post", "/credits/take", {"amounts": {"ai": "3"}}, id="an amount given as text"),
        pytest.param("post", "/credits/take", {"amounts": {"ai": True}}, id="an amount given as a bool"),
        pytest.param("post", "/credits/take", {"amounts": {"ai": 1.5}}, id="a fraction"),
        pytest.param("post", "/credits/take", {"amounts": {f"n{i}": 1 for i in range(101)}}, id="more than a hundred amounts"),
        pytest.param("post", "/credits/take", MOVE | {"key": ""}, id="an empty key"),
        pytest.param("post", "/credits/give", MOVE | {"key": 7}, id="a key that is not text"),
        pytest.param("post", "/credits/take", MOVE | {"keys": "k"}, id="an unknown field"),
        pytest.param("put", "/credits", {"names": "ai", "capacity": 10}, id="names given as text"),
        pytest.param("put", "/credits", {"names": [f"n{i}" for i in range(101)], "capacity": 10}, id="more than a hundred names"),
        pytest.param("put", "/credits", {"names": ["ai"]}, id="no capacity"),
        pytest.param("put", "/credits", {"names": ["ai"], "capacity": "10"}, id="a capacity given as text"),
        pytest.param("put", "/credits", CREATE | {"refill": "steady"}, id="a refill given as text"),
        pytest.param("put", "/credits", CREATE | {"refill": {"mode": "steady", "every": 5}}, id="an unknown field in the refill"),
        pytest.param("put", "/credits", CREATE | {"start": "3"}, id="a start given as text"),
        pytest.param("put", "/credits", CREATE | {"capacity": True}, id="a capacity given as a bool"),
        pytest.param("put", "/credits", CREATE | {"capacity": 10.5}, id="a capacity given as a fraction"),
        pytest.param("put", "/credits", CREATE | {"capacity": 10.0}, id="a capacity given as a float"),
        pytest.param("put", "/credits", CREATE | {"start": True}, id="a start given as a bool"),
        pytest.param("put", "/credits", CREATE | {"start": 1.5}, id="a start given as a fraction"),
        pytest.param(
            "put",
            "/credits",
            steady(amount=True),
            id="a refill amount given as a bool",
        ),
        pytest.param(
            "put",
            "/credits",
            steady(amount="5"),
            id="a refill amount given as text",
        ),
        pytest.param(
            "put",
            "/credits",
            steady(amount=1.5),
            id="a refill amount given as a fraction",
        ),
        pytest.param(
            "put",
            "/credits",
            steady(per=True),
            id="a refill period given as a bool",
        ),
        pytest.param(
            "put",
            "/credits",
            steady(per="60"),
            id="a refill period given as text",
        ),
        pytest.param(
            "put",
            "/credits",
            steady(per=1.5),
            id="a refill period given as a fraction",
        ),
        pytest.param("put", "/credits", CREATE | {"refill": {"mode": 7}}, id="a mode that is not text"),
        pytest.param("put", "/credits", CREATE | {"names": ["ai", 7]}, id="a name that is not text"),
        pytest.param("put", "/credits", {"capacity": 10}, id="no names"),
        pytest.param("post", "/credits/read", {"names": [f"n{i}" for i in range(101)]}, id="reading more than a hundred"),
        pytest.param("post", "/credits/delete", {"names": "ai"}, id="deleting names given as text"),
    ],
)
def test_a_body_that_is_not_one_never_reaches_the_controller(client, method, path, body):
    credits = Mock()
    page = client(credits=credits).request(method.upper(), path, json=body)
    assert "detail" in shown(page)
    assert credits.mock_calls == []


def test_a_create_body_is_held_to_whole_numbers_and_known_fields_by_name(client):
    pages = [
        client().put("/credits", json=body)
        for body in (CREATE | {"capacity": True}, steady(per="60"), steady(every=60), CREATE | {"start": 1.5, "app": "other"})
    ]
    assert [shown(page) for page in pages] == [
        {"detail": "The capacity, start, and the refill's amount and period are whole numbers."},
        {"detail": "The capacity, start, and the refill's amount and period are whole numbers."},
        {"detail": "Unknown fields: refill.every."},
        {"detail": "Unknown fields: app."},
    ]


@pytest.mark.parametrize(
    "method, path, body",
    [
        pytest.param("put", "/credits", CREATE | {"app": "other"}, id="creating"),
        pytest.param("post", "/credits/take", MOVE | {"app": "other"}, id="taking"),
        pytest.param("post", "/credits/give", MOVE | {"app": "other"}, id="giving"),
        pytest.param("post", "/credits/charge", MOVE | {"app": "other"}, id="charging"),
        pytest.param("post", "/credits/read", NAMES | {"app": "other"}, id="reading"),
        pytest.param("post", "/credits/delete", NAMES | {"app": "other"}, id="deleting"),
    ],
)
def test_the_caller_is_the_app_the_token_names(client, method, path, body):
    credits = Mock()
    page = client(credits=credits).request(method.upper(), path, json=body)
    detail = shown(page)["detail"]
    assert detail == "Unknown fields: app." if path == "/credits" else [problem["loc"] for problem in detail] == [["body", "app"]]
    assert credits.mock_calls == []


EVERY_ROUTE = [
    pytest.param("put", "/credits", CREATE, "create", Created(), id="creating"),
    pytest.param("post", "/credits/take", MOVE, "take", Taken({"ai": 7}), id="taking"),
    pytest.param("post", "/credits/give", MOVE, "give", Given({"ai": 7}), id="giving"),
    pytest.param("post", "/credits/charge", MOVE, "charge", Charged({"ai": 7}), id="charging"),
    pytest.param("post", "/credits/read", NAMES, "read", BalancesRead((AI,)), id="reading"),
    pytest.param("get", "/credits", None, "list", BalancesListed((), None), id="listing"),
    pytest.param("post", "/credits/delete", NAMES, "delete", Deleted(), id="deleting"),
]


@pytest.mark.parametrize("method, path, body, name, result", EVERY_ROUTE)
def test_credit_calls_are_counted_apart_at_6000_a_minute(client, method, path, body, name, result):
    web = client(credits=Mock(**{f"{name}.return_value": result}))
    web.request(method.upper(), path, json=body)
    counted = [(call.args[0].key, call.args[0].limit, call.args[0].amount) for call in web.app.state.apps.throttle.call_args_list]
    assert counted == [("credits-ip:testclient", 12000, 1), ("credits-app:billing", 6000, 1)]


@pytest.mark.parametrize("method, path, body, name, result", EVERY_ROUTE)
def test_a_caller_over_the_credit_limit_is_told_when_to_come_back(client, method, path, body, name, result):
    credits = Mock()
    page = client(credits=credits, throttle=Limited(42)).request(method.upper(), path, json=body)
    assert (page.headers["Retry-After"], shown(page)) == ("42", {"detail": "Too many requests."})
    assert credits.mock_calls == []


THREE = ["ai", "gpu", "tpu"]
LISTS = [
    pytest.param("put", "/credits", {"names": THREE, "capacity": 10}, "create", Created(), id="creating"),
    pytest.param("post", "/credits/take", {"amounts": dict.fromkeys(THREE, 1)}, "take", Taken({}), id="taking"),
    pytest.param("post", "/credits/give", {"amounts": dict.fromkeys(THREE, 1)}, "give", Given({}), id="giving"),
    pytest.param("post", "/credits/charge", {"amounts": dict.fromkeys(THREE, 1)}, "charge", Charged({}), id="charging"),
    pytest.param("post", "/credits/read", {"names": THREE}, "read", BalancesRead(()), id="reading"),
    pytest.param("post", "/credits/delete", {"names": THREE}, "delete", Deleted(), id="deleting"),
]


@pytest.mark.parametrize("method, path, body, name, result", LISTS)
def test_a_list_counts_once_for_each_balance(client, method, path, body, name, result):
    web = client(credits=Mock(**{f"{name}.return_value": result}))
    web.request(method.upper(), path, json=body)
    counted = [(call.args[0].key, call.args[0].limit, call.args[0].amount) for call in web.app.state.apps.throttle.call_args_list]
    assert counted == [
        ("credits-ip:testclient", 12000, 1),
        ("credits-app:billing", 6000, 1),
        ("credits-app:billing", 6000, 2),
        ("credits-ip:testclient", 12000, 2),
    ]


@pytest.mark.parametrize("method, path, body, name, result", LISTS)
def test_a_list_over_the_limit_is_refused_whole(client, method, path, body, name, result):
    credits = Mock()
    web = client(credits=credits)
    web.app.state.apps.throttle.return_value = None
    web.app.state.apps.throttle.side_effect = lambda counted: Passed() if counted.counts_refused else Limited(30)
    page = web.request(method.upper(), path, json=body)
    assert (page.headers["Retry-After"], shown(page)) == ("30", {"detail": "Too many requests."})
    assert credits.mock_calls == []


def test_a_name_given_twice_is_counted_and_sent_once(client):
    credits = Mock(read=Mock(return_value=BalancesRead(())))
    web = client(credits=credits)
    web.post("/credits/read", json={"names": ["ai", "ai", "gpu"]})
    credits.read.assert_called_once_with(ReadBalances("billing", ("ai", "gpu")))
    assert [call.args[0].amount for call in web.app.state.apps.throttle.call_args_list] == [1, 1, 1, 1]


SURROGATE_BODIES = [
    pytest.param("put", "/credits", '{"names": ["a\\ud800"], "capacity": 10}', id="creating"),
    pytest.param("post", "/credits/take", '{"amounts": {"a\\ud800": 1}}', id="taking"),
    pytest.param("post", "/credits/give", '{"amounts": {"a\\udfff": 1}}', id="giving"),
    pytest.param("post", "/credits/charge", '{"amounts": {"a\\ud800": 1}}', id="charging"),
    pytest.param("post", "/credits/read", '{"names": ["a\\ud800"]}', id="reading"),
    pytest.param("post", "/credits/delete", '{"names": ["ai", "a\\ud800"]}', id="deleting"),
]
JSON = {"Content-Type": "application/json"}


@pytest.mark.parametrize("method, path, body", SURROGATE_BODIES)
def test_a_caller_without_a_token_is_turned_away_whatever_its_body_holds(client, method, path, body):
    credits = Mock()
    page = client(credits=credits).request(method.upper(), path, content=body, headers=JSON | {"Authorization": ""})
    assert shown(page) == {"detail": "A bearer token is required."}
    assert credits.mock_calls == []


@pytest.mark.parametrize("method, path, body", SURROGATE_BODIES)
def test_a_counted_caller_sending_a_lone_surrogate_is_answered_as_the_module_says(client, method, path, body):
    name = {"put": "create", "post": path.rsplit("/", 1)[-1]}[method]
    refused = Rejected("A balance's name is 1 to 200 characters, with no control or surrogate characters.")
    web = client(credits=Mock(**{f"{name}.return_value": refused}))
    page = web.request(method.upper(), path, content=body, headers=JSON)
    assert shown(page) == {"detail": refused.reason}
    assert [call.args[0].key.split(":")[0] for call in web.app.state.apps.throttle.call_args_list][:2] == ["credits-ip", "credits-app"]


@pytest.mark.parametrize(
    "body, shown_loc",
    [
        pytest.param('{"amounts": {"\\ud800": "x"}}', ["body", "amounts", "\ufffd" * 3], id="an amount's name in a refusal"),
        pytest.param('{"amounts": {"ai": 1}, "k\\ud800": 1}', ["body"], id="an unknown field's name in a refusal"),
        pytest.param('{"amounts": {"ai": 1}, "key": "k\\ud800"}', ["body", "key"], id="a key that is not text"),
    ],
)
def test_a_refusal_never_echoes_text_that_cannot_be_sent(client, body, shown_loc):
    credits = Mock()
    page = client(credits=credits).post("/credits/take", content=body, headers=JSON)
    assert [problem["loc"] for problem in shown(page)["detail"]] == [shown_loc]
    assert credits.mock_calls == []


def test_an_unknown_field_of_a_create_is_named_without_text_that_cannot_be_sent(client):
    body = '{"names": ["ai"], "capacity": 10, "a\\ud800": 1, "refill": {"mode": "never", "p\\udfff": 1}}'
    page = client().put("/credits", content=body, headers=JSON)
    assert shown(page) == {"detail": "Unknown fields: a\\ud800, refill.p\\udfff."}


DEEP = "[" * 5000 + "]" * 5000


@pytest.mark.parametrize("method, path, body, name, result", EVERY_ROUTE)
def test_a_body_too_deep_to_read_is_a_client_error(client, method, path, body, name, result):
    credits = Mock(**{f"{name}.return_value": result})
    page = client(credits=credits).request(method.upper(), path, content=DEEP, headers=JSON)
    assert page.status_code < 500
    assert (credits.mock_calls == []) is (method != "get")


@pytest.mark.parametrize(
    "method, path, body, name, result, status",
    [
        pytest.param("put", "/credits", CREATE, "create", Created(), 204, id="created"),
        pytest.param("put", "/credits", CREATE, "create", Rejected("No."), 422, id="create rejected"),
        pytest.param("put", "/credits", CREATE, "create", Full(FULL), 422, id="full"),
        pytest.param("put", "/credits", CREATE, "create", Unreachable(), 503, id="create unreachable"),
        pytest.param("post", "/credits/take", MOVE, "take", Taken({"ai": 7}), 200, id="taken"),
        pytest.param("post", "/credits/take", MOVE, "take", Short({"ai": 2}, 108), 200, id="short"),
        pytest.param("post", "/credits/take", MOVE, "take", Missing(("ai",)), 404, id="take missing"),
        pytest.param("post", "/credits/take", MOVE, "take", Rejected("No."), 422, id="take rejected"),
        pytest.param("post", "/credits/take", MOVE, "take", Unreachable(), 503, id="take unreachable"),
        pytest.param("post", "/credits/give", MOVE, "give", Given({"ai": 7}), 200, id="given"),
        pytest.param("post", "/credits/give", MOVE, "give", Missing(("ai",)), 404, id="give missing"),
        pytest.param("post", "/credits/charge", MOVE, "charge", Charged({"ai": -1}), 200, id="charged"),
        pytest.param("post", "/credits/charge", MOVE, "charge", Missing(("ai",)), 404, id="charge missing"),
        pytest.param("post", "/credits/read", NAMES, "read", BalancesRead((AI,)), 200, id="read"),
        pytest.param("post", "/credits/read", NAMES, "read", Missing(("ai",)), 404, id="read missing"),
        pytest.param("get", "/credits", None, "list", BalancesListed((), None), 200, id="listed"),
        pytest.param("get", "/credits", None, "list", Rejected("No."), 422, id="list rejected"),
        pytest.param("post", "/credits/delete", NAMES, "delete", Deleted(), 204, id="deleted"),
        pytest.param("post", "/credits/delete", NAMES, "delete", Unreachable(), 503, id="delete unreachable"),
    ],
)
def test_each_answer_has_its_status(client, method, path, body, name, result, status):
    page = client(credits=Mock(**{f"{name}.return_value": result})).request(method.upper(), path, json=body)
    assert page.status_code == status
