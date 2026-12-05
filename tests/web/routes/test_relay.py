import json
from unittest.mock import Mock

import pytest

from app.modules.apps.contract import Admitted, AppId, Limited, Passed
from app.modules.relay.contract import (
    CancelDeliveries,
    Cancelled,
    DeliveriesListed,
    DeliveriesRead,
    DeliveryId,
    DeliveryView,
    Full,
    ListDeliveries,
    PublicationId,
    ReadDeliveries,
    Refused,
    Rejected,
    SendJobs,
    Sent,
    Short,
    TooLarge,
    Unknown,
    Unreachable,
)
from app.web.body_limit import MOST_BODY, TOO_LARGE, BodyLimit

UNAVAILABLE = {"detail": "A dependency is unavailable."}
NO_SUCH_APP = {"detail": "No such app, or it does not accept this from you."}
NO_SUCH_DELIVERY = {"detail": "No such delivery."}
JOB = {"to": "shop", "name": "print-label", "payload": {"order": 7}}
IDS = {"ids": ["d1", "d2"]}
SHOP = DeliveryView(DeliveryId("d1"), "job", "shop", "print-label", "pending", 0, None, None)
CRM = DeliveryView(DeliveryId("d2"), "event", "crm", "order-shipped", "failed", 6, 500, PublicationId("p1"))
SHOWN_SHOP = {
    "id": "d1",
    "kind": "job",
    "to": "shop",
    "name": "print-label",
    "status": "pending",
    "attempts": 0,
    "http_status": None,
    "publication": None,
}
SHOWN_CRM = {
    "id": "d2",
    "kind": "event",
    "to": "crm",
    "name": "order-shipped",
    "status": "failed",
    "attempts": 6,
    "http_status": 500,
    "publication": "p1",
}
JSON = {"Content-Type": "application/json"}


def shown(page):
    return page.json() if page.content else ""


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(
            Sent({"shop": DeliveryId("d1")}, {"labels:acme": 1}), {"ids": {"shop": "d1"}, "charged": {"labels:acme": 1}}, id="sent"
        ),
        pytest.param(Sent({"shop": DeliveryId("d1")}, {}), {"ids": {"shop": "d1"}, "charged": {}}, id="sent with nothing spent"),
        pytest.param(Unknown(), NO_SUCH_APP, id="no such app"),
        pytest.param(Short(30), {"detail": "A balance to spend from is short."}, id="short"),
        pytest.param(Short(None), {"detail": "A balance to spend from is short."}, id="short for good"),
        pytest.param(Full(), {"detail": "The receiver has 10,000 deliveries waiting, or 1,000 from this sender."}, id="the queue is full"),
        pytest.param(TooLarge(), {"detail": "A payload is at most 64 KiB (65,536 bytes) once encoded."}, id="too large"),
        pytest.param(Rejected("A job's name is wrong."), {"detail": "A job's name is wrong."}, id="rejected"),
        pytest.param(
            Refused(), {"detail": "The app is disabled, or its token was issued before its last cut-off."}, id="the sender is refused"
        ),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_sending(client, result, expected):
    assert shown(client(relay=Mock(send=Mock(return_value=result))).post("/jobs", json=JOB)) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(DeliveriesRead((SHOP,)), SHOWN_SHOP, id="read"),
        pytest.param(Unknown(), NO_SUCH_DELIVERY, id="no such delivery"),
        pytest.param(Rejected("A delivery's ID is wrong."), {"detail": "A delivery's ID is wrong."}, id="rejected"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_reading_one(client, result, expected):
    assert shown(client(relay=Mock(read=Mock(return_value=result))).get("/deliveries/d1")) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(DeliveriesRead((SHOP, CRM)), {"deliveries": [SHOWN_SHOP, SHOWN_CRM]}, id="read in the order named"),
        pytest.param(Unknown(), NO_SUCH_DELIVERY, id="no such delivery"),
        pytest.param(Rejected("Name 1 to 100 deliveries at a time."), {"detail": "Name 1 to 100 deliveries at a time."}, id="rejected"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_reading(client, result, expected):
    assert shown(client(relay=Mock(read=Mock(return_value=result))).post("/deliveries/read", json=IDS)) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(
            DeliveriesListed((SHOP, CRM), DeliveryId("d2")), {"deliveries": [SHOWN_SHOP, SHOWN_CRM], "next": "d2"}, id="a page and more"
        ),
        pytest.param(DeliveriesListed((), None), {"deliveries": [], "next": None}, id="the last page"),
        pytest.param(Rejected("A status is wrong."), {"detail": "A status is wrong."}, id="rejected"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_listing(client, result, expected):
    assert shown(client(relay=Mock(list=Mock(return_value=result))).get("/deliveries")) == expected


@pytest.mark.parametrize(
    "result, expected",
    [
        pytest.param(Cancelled((DeliveryId("d1"),)), {"cancelled": ["d1"]}, id="one of two cancelled"),
        pytest.param(Cancelled(()), {"cancelled": []}, id="none was waiting"),
        pytest.param(Rejected("Name 1 to 100 deliveries at a time."), {"detail": "Name 1 to 100 deliveries at a time."}, id="rejected"),
        pytest.param(Unreachable(), UNAVAILABLE, id="the database is down"),
    ],
)
def test_cancelling(client, result, expected):
    assert shown(client(relay=Mock(cancel=Mock(return_value=result))).post("/deliveries/cancel", json=IDS)) == expected


@pytest.mark.parametrize(
    "method, path, body, name, result, status",
    [
        pytest.param("post", "/jobs", JOB, "send", Sent({}, {}), 200, id="sent"),
        pytest.param("post", "/jobs", JOB, "send", Unknown(), 404, id="unknown"),
        pytest.param("post", "/jobs", JOB, "send", Short(30), 402, id="short"),
        pytest.param("post", "/jobs", JOB, "send", Full(), 429, id="full"),
        pytest.param("post", "/jobs", JOB, "send", TooLarge(), 413, id="too large"),
        pytest.param("post", "/jobs", JOB, "send", Rejected("No."), 422, id="send rejected"),
        pytest.param("post", "/jobs", JOB, "send", Refused(), 401, id="refused"),
        pytest.param("post", "/jobs", JOB, "send", Unreachable(), 503, id="send unreachable"),
        pytest.param("get", "/deliveries/d1", None, "read", DeliveriesRead((SHOP,)), 200, id="read one"),
        pytest.param("get", "/deliveries/d1", None, "read", Unknown(), 404, id="read one unknown"),
        pytest.param("get", "/deliveries/d1", None, "read", Rejected("No."), 422, id="read one rejected"),
        pytest.param("get", "/deliveries/d1", None, "read", Unreachable(), 503, id="read one unreachable"),
        pytest.param("post", "/deliveries/read", IDS, "read", DeliveriesRead((SHOP,)), 200, id="read"),
        pytest.param("post", "/deliveries/read", IDS, "read", Unknown(), 404, id="read unknown"),
        pytest.param("post", "/deliveries/read", IDS, "read", Rejected("No."), 422, id="read rejected"),
        pytest.param("post", "/deliveries/read", IDS, "read", Unreachable(), 503, id="read unreachable"),
        pytest.param("get", "/deliveries", None, "list", DeliveriesListed((), None), 200, id="listed"),
        pytest.param("get", "/deliveries", None, "list", Rejected("No."), 422, id="list rejected"),
        pytest.param("get", "/deliveries", None, "list", Unreachable(), 503, id="list unreachable"),
        pytest.param("post", "/deliveries/cancel", IDS, "cancel", Cancelled(()), 200, id="cancelled"),
        pytest.param("post", "/deliveries/cancel", IDS, "cancel", Rejected("No."), 422, id="cancel rejected"),
        pytest.param("post", "/deliveries/cancel", IDS, "cancel", Unreachable(), 503, id="cancel unreachable"),
    ],
)
def test_each_answer_has_its_status(client, method, path, body, name, result, status):
    page = client(relay=Mock(**{f"{name}.return_value": result})).request(method.upper(), path, json=body)
    assert page.status_code == status


def test_a_short_balance_says_when_to_come_back_when_it_knows(client):
    pages = [client(relay=Mock(send=Mock(return_value=Short(wait)))).post("/jobs", json=JOB) for wait in (30, None)]
    assert [page.headers.get("Retry-After") for page in pages] == ["30", None]


@pytest.mark.parametrize(
    "to",
    [
        pytest.param("nobody", id="no such app"),
        pytest.param("shop", id="an app that does not take the job"),
        pytest.param("crm", id="an app that does not take it from this sender"),
        pytest.param(["shop", "nobody"], id="one of several"),
    ],
)
def test_every_refusal_of_a_target_reads_the_same(client, to):
    page = client(relay=Mock(send=Mock(return_value=Unknown()))).post("/jobs", json=JOB | {"to": to})
    assert (page.status_code, shown(page), page.headers.get("Retry-After")) == (404, NO_SUCH_APP, None)


ANSWERS = {
    "send": Sent({}, {}),
    "read": DeliveriesRead((SHOP,)),
    "list": DeliveriesListed((), None),
    "cancel": Cancelled(()),
}


@pytest.mark.parametrize(
    "method, path, body, name, command",
    [
        pytest.param("post", "/jobs", JOB, "send", SendJobs("billing", ("shop",), "print-label", '{"order":7}'), id="one target"),
        pytest.param(
            "post",
            "/jobs",
            {
                "to": ["shop", "crm", "shop"],
                "name": "refund",
                "payload": [1, "two", None, True, 2.5],
                "max_wait": 3600,
                "spend": {"labels:acme": 2},
                "key": "order-7",
            },
            "send",
            SendJobs("billing", ("shop", "crm"), "refund", '[1,"two",null,true,2.5]', 3600, {"labels:acme": 2}, "order-7"),
            id="several targets, each once, and every field",
        ),
        pytest.param(
            "post",
            "/jobs",
            JOB | {"spend": None, "max_wait": None, "key": None},
            "send",
            SendJobs("billing", ("shop",), "print-label", '{"order":7}'),
            id="nulls are left out",
        ),
        pytest.param("get", "/deliveries/d1", None, "read", ReadDeliveries("billing", ("d1",)), id="read one"),
        pytest.param(
            "post",
            "/deliveries/read",
            {"ids": ["d1", "d2", "d1"]},
            "read",
            ReadDeliveries("billing", ("d1", "d2")),
            id="read, each ID once",
        ),
        pytest.param("get", "/deliveries", None, "list", ListDeliveries("billing"), id="the first page"),
        pytest.param(
            "get",
            "/deliveries?status=failed&publication=p1&after=d2",
            None,
            "list",
            ListDeliveries("billing", "failed", "p1", "d2"),
            id="a page by status and publication, after an ID",
        ),
        pytest.param("post", "/deliveries/cancel", IDS, "cancel", CancelDeliveries("billing", ("d1", "d2")), id="cancel"),
    ],
)
def test_a_request_becomes_exactly_that_command(client, method, path, body, name, command):
    relay = Mock(**{f"{name}.return_value": ANSWERS[name]})
    client(relay=relay).request(method.upper(), path, json=body)
    getattr(relay, name).assert_called_once_with(command)


def test_a_payload_keeps_its_letters(client):
    relay = Mock(send=Mock(return_value=Sent({}, {})))
    client(relay=relay).post("/jobs", content=json.dumps(JOB | {"payload": "ação ✓"}), headers=JSON)
    assert relay.send.call_args.args[0].payload == '"ação ✓"'


def test_a_payload_sent_escaped_arrives_unescaped(client):
    relay = Mock(send=Mock(return_value=Sent({}, {})))
    body = json.dumps(JOB | {"payload": {"ação": "✓ 😀"}}, ensure_ascii=True)
    client(relay=relay).post("/jobs", content=body, headers=JSON)
    assert relay.send.call_args.args[0].payload == '{"ação":"✓ 😀"}'


def test_a_missing_payload_is_null(client):
    relay = Mock(send=Mock(return_value=Sent({}, {})))
    web = client(relay=relay)
    web.post("/jobs", json={"to": "shop", "name": "print-label"})
    web.post("/jobs", json={"to": "shop", "name": "print-label", "payload": None})
    assert [call.args[0].payload for call in relay.send.call_args_list] == ["null", "null"]


def test_a_payload_is_never_shown_in_a_refusal(client):
    relay = Mock()
    page = client(relay=relay).post("/jobs", json=JOB | {"payload": "secret-7", "max_wait": "soon", "extra": "secret-8"})
    assert page.status_code == 422
    assert "secret" not in page.text
    assert relay.mock_calls == []


def test_the_largest_payload_fits_the_body_limit_however_it_is_escaped(client):
    """A payload of 65,536 bytes once encoded, every letter two bytes, is three times as long written as ASCII escapes:
    still under the body limit, and it reaches the module as its 65,536 bytes, not as the escapes."""
    relay = Mock(send=Mock(return_value=Sent({}, {})))
    web = client(relay=relay)
    web.app.add_middleware(BodyLimit)
    body = json.dumps(JOB | {"payload": "é" * 32_767}, ensure_ascii=True)
    page = web.post("/jobs", content=body, headers=JSON)
    assert (page.status_code, len(body) > 3 * 65_536 - 10, len(body) < MOST_BODY) == (200, True, True)
    assert len(relay.send.call_args.args[0].payload.encode()) == 65_536


def test_a_body_over_the_limit_is_413_before_anything_is_read(client):
    relay = Mock()
    web = client(relay=relay)
    web.app.add_middleware(BodyLimit)
    page = web.post("/jobs", content=json.dumps(JOB | {"payload": "x" * MOST_BODY}), headers=JSON)
    assert (page.status_code, shown(page)) == (413, {"detail": TOO_LARGE})
    assert relay.mock_calls == []
    assert web.app.state.apps.mock_calls == []


@pytest.mark.parametrize("depth", [100, 1000, 10_000, 50_000, 100_000])
def test_a_deeply_nested_payload_is_never_a_server_error(client, depth):
    relay = Mock(send=Mock(return_value=Rejected("The payload must be a JSON value whose text is valid UTF-8.")))
    body = '{"to": "shop", "name": "print-label", "payload": ' + "[" * depth + "]" * depth + "}"
    page = client(relay=relay).post("/jobs", content=body, headers=JSON)
    assert page.status_code < 500
    assert "[[" not in page.text


def test_the_sender_is_the_app_the_token_names(client):
    relay = Mock(send=Mock(return_value=Sent({}, {})))
    web = client(relay=relay, authenticate=Admitted(AppId("billing"), 1_767_225_600))
    page = web.post("/jobs", json=JOB | {"sender": "shop"})
    assert shown(page) == {"detail": "Unknown fields: sender."}
    assert relay.mock_calls == []
    web.post("/jobs", json=JOB)
    command = relay.send.call_args.args[0]
    assert (command.app, command.issued_at) == ("billing", 1_767_225_600)


@pytest.mark.parametrize(
    "body",
    [
        pytest.param({"name": "print-label"}, id="no target"),
        pytest.param({"to": "shop"}, id="no name"),
        pytest.param(JOB | {"to": 7}, id="a target that is not text"),
        pytest.param(JOB | {"to": ["shop", 7]}, id="one of the targets is not text"),
        pytest.param(JOB | {"to": {"shop": 1}}, id="targets given as an object"),
        pytest.param(JOB | {"name": 7}, id="a name that is not text"),
        pytest.param(JOB | {"max_wait": True}, id="max_wait given as a bool"),
        pytest.param(JOB | {"max_wait": "60"}, id="max_wait given as text"),
        pytest.param(JOB | {"max_wait": 1.5}, id="max_wait given as a fraction"),
        pytest.param(JOB | {"max_wait": 60.0}, id="max_wait given as a float"),
        pytest.param(JOB | {"spend": "labels"}, id="spend given as text"),
        pytest.param(JOB | {"spend": ["labels"]}, id="spend given as a list"),
        pytest.param(JOB | {"spend": {"labels": True}}, id="an amount given as a bool"),
        pytest.param(JOB | {"spend": {"labels": "1"}}, id="an amount given as text"),
        pytest.param(JOB | {"spend": {"labels": 1.5}}, id="an amount given as a fraction"),
        pytest.param(JOB | {"key": 7}, id="a key that is not text"),
        pytest.param(JOB | {"app": "shop"}, id="an unknown field"),
        pytest.param([JOB], id="a list"),
    ],
)
def test_a_send_that_is_not_one_never_reaches_the_controller(client, body):
    relay = Mock()
    page = client(relay=relay).post("/jobs", json=body)
    assert (page.status_code, "detail" in shown(page)) == (422, True)
    assert relay.mock_calls == []


@pytest.mark.parametrize(
    "path, body",
    [
        pytest.param("/deliveries/read", {}, id="read without IDs"),
        pytest.param("/deliveries/read", {"ids": "d1"}, id="read IDs given as text"),
        pytest.param("/deliveries/read", {"ids": ["d1", 7]}, id="read an ID that is not text"),
        pytest.param("/deliveries/read", IDS | {"app": "shop"}, id="read with an unknown field"),
        pytest.param("/deliveries/cancel", {"ids": "d1"}, id="cancel IDs given as text"),
        pytest.param("/deliveries/cancel", {"ids": [None]}, id="cancel an ID that is null"),
        pytest.param("/deliveries/cancel", IDS | {"sender": "shop"}, id="cancel with an unknown field"),
    ],
)
def test_a_request_about_deliveries_that_is_not_one_never_reaches_the_controller(client, path, body):
    relay = Mock()
    page = client(relay=relay).post(path, json=body)
    assert (page.status_code, "detail" in shown(page)) == (422, True)
    assert relay.mock_calls == []


SENDS = [
    pytest.param(JOB, 1, id="one target"),
    pytest.param(JOB | {"to": ["shop"]}, 1, id="a list of one"),
    pytest.param(JOB | {"to": ["shop", "crm", "shop", "desk"]}, 3, id="three targets, one named twice"),
]


@pytest.mark.parametrize("body, targets", SENDS)
def test_sends_are_counted_apart_and_once_for_each_target(client, body, targets):
    web = client(relay=Mock(send=Mock(return_value=Sent({}, {}))))
    web.post("/jobs", json=body)
    counted = [(call.args[0].key, call.args[0].limit, call.args[0].amount) for call in web.app.state.apps.throttle.call_args_list]
    extra = [("send-app:billing", 600, targets - 1), ("send-ip:testclient", 1200, targets - 1)] if targets > 1 else []
    assert counted == [("send-ip:testclient", 1200, 1), ("send-app:billing", 600, 1), *extra]


@pytest.mark.parametrize(
    "to",
    [
        pytest.param([f"app-{i}" for i in range(101)], id="101 apps"),
        pytest.param(["shop"] * 101, id="one app named 101 times"),
        pytest.param(["shop"] * 150, id="one app named 150 times"),
    ],
)
def test_a_send_naming_more_than_100_apps_is_refused_before_it_is_counted_or_sent(client, to):
    relay = Mock()
    web = client(relay=relay)
    page = web.post("/jobs", json=JOB | {"to": to})
    assert ([problem["loc"] for problem in shown(page)["detail"]], page.status_code) == (
        [["body", "to", "str"], ["body", "to", "list[str]"]],
        422,
    )
    assert [call.args[0].amount for call in web.app.state.apps.throttle.call_args_list] == [1, 1]
    assert relay.mock_calls == []


def test_a_send_over_the_limit_is_refused_whole(client):
    relay = Mock()
    web = client(relay=relay)
    web.app.state.apps.throttle.return_value = None
    web.app.state.apps.throttle.side_effect = lambda counted: Passed() if counted.counts_refused else Limited(30)
    page = web.post("/jobs", json=JOB | {"to": ["shop", "crm"]})
    assert (page.status_code, page.headers["Retry-After"], shown(page)) == (429, "30", {"detail": "Too many requests."})
    assert relay.mock_calls == []


OTHER_ROUTES = [
    pytest.param("get", "/deliveries/d1", None, "read", DeliveriesRead((SHOP,)), id="reading one"),
    pytest.param("post", "/deliveries/read", {"ids": ["d1"]}, "read", DeliveriesRead((SHOP,)), id="reading"),
    pytest.param("get", "/deliveries", None, "list", DeliveriesListed((), None), id="listing"),
    pytest.param("post", "/deliveries/cancel", {"ids": ["d1"]}, "cancel", Cancelled(()), id="cancelling"),
]


@pytest.mark.parametrize("method, path, body, name, result", OTHER_ROUTES)
def test_reading_listing_and_cancelling_are_counted_as_calls(client, method, path, body, name, result):
    web = client(relay=Mock(**{f"{name}.return_value": result}))
    web.request(method.upper(), path, json=body)
    counted = [(call.args[0].key, call.args[0].limit, call.args[0].amount) for call in web.app.state.apps.throttle.call_args_list]
    assert counted == [("ip:testclient", 1200, 1), ("app:billing", 600, 1)]


ID_LISTS = [
    pytest.param("/deliveries/read", "read", DeliveriesRead(()), id="reading"),
    pytest.param("/deliveries/cancel", "cancel", Cancelled(()), id="cancelling"),
]


@pytest.mark.parametrize("path, name, result", ID_LISTS)
def test_a_list_of_ids_counts_once_for_each_id(client, path, name, result):
    relay = Mock(**{f"{name}.return_value": result})
    web = client(relay=relay)
    web.post(path, json={"ids": ["d1", "d2", "d1", "d3"]})
    counted = [(call.args[0].key, call.args[0].limit, call.args[0].amount) for call in web.app.state.apps.throttle.call_args_list]
    assert counted == [("ip:testclient", 1200, 1), ("app:billing", 600, 1), ("app:billing", 600, 2), ("ip:testclient", 1200, 2)]
    assert getattr(relay, name).call_args.args[0].ids == ("d1", "d2", "d3")


@pytest.mark.parametrize("path, name, result", ID_LISTS)
def test_a_list_of_ids_over_the_limit_is_refused_whole(client, path, name, result):
    relay = Mock()
    web = client(relay=relay)
    web.app.state.apps.throttle.return_value = None
    web.app.state.apps.throttle.side_effect = lambda counted: Passed() if counted.counts_refused else Limited(30)
    page = web.post(path, json={"ids": ["d1", "d2"]})
    assert (page.status_code, page.headers["Retry-After"], shown(page)) == (429, "30", {"detail": "Too many requests."})
    assert relay.mock_calls == []


@pytest.mark.parametrize("path, name, result", ID_LISTS)
@pytest.mark.parametrize(
    "ids", [pytest.param([f"d{i}" for i in range(101)], id="101 IDs"), pytest.param(["d1"] * 101, id="one ID 101 times")]
)
def test_a_list_of_more_than_100_ids_is_refused_before_it_is_counted_or_sent(client, path, name, result, ids):
    relay = Mock()
    web = client(relay=relay)
    page = web.post(path, json={"ids": ids})
    assert ([problem["loc"] for problem in shown(page)["detail"]], page.status_code) == ([["body", "ids"]], 422)
    assert [call.args[0].amount for call in web.app.state.apps.throttle.call_args_list] == [1, 1]
    assert relay.mock_calls == []


EVERY_ROUTE = [pytest.param("post", "/jobs", JOB, "send", Sent({}, {}), id="sending"), *OTHER_ROUTES]


@pytest.mark.parametrize("method, path, body, name, result", EVERY_ROUTE)
def test_a_caller_over_the_limit_is_told_when_to_come_back(client, method, path, body, name, result):
    relay = Mock()
    page = client(relay=relay, throttle=Limited(42)).request(method.upper(), path, json=body)
    assert (page.headers["Retry-After"], shown(page)) == ("42", {"detail": "Too many requests."})
    assert relay.mock_calls == []


SURROGATE_BODIES = [
    pytest.param("post", "/jobs", '{"to": "sh\\ud800", "name": "print-label", "payload": "\\udfff"}', "send", id="sending"),
    pytest.param("post", "/deliveries/read", '{"ids": ["d\\ud800"]}', "read", id="reading"),
    pytest.param("post", "/deliveries/cancel", '{"ids": ["d\\udfff"]}', "cancel", id="cancelling"),
]


@pytest.mark.parametrize("method, path, body, name", SURROGATE_BODIES)
def test_a_caller_without_a_token_is_turned_away_whatever_its_body_holds(client, method, path, body, name):
    relay = Mock()
    page = client(relay=relay).request(method.upper(), path, content=body, headers=JSON | {"Authorization": ""})
    assert shown(page) == {"detail": "A bearer token is required."}
    assert relay.mock_calls == []


@pytest.mark.parametrize("method, path, body, name", SURROGATE_BODIES)
def test_a_counted_caller_sending_a_lone_surrogate_is_answered_as_the_module_says(client, method, path, body, name):
    refused = Rejected("No control or surrogate characters.")
    web = client(relay=Mock(**{f"{name}.return_value": refused}))
    page = web.request(method.upper(), path, content=body, headers=JSON)
    assert shown(page) == {"detail": refused.reason}
    assert [call.args[0].key.split(":")[0] for call in web.app.state.apps.throttle.call_args_list][:2] in (
        ["send-ip", "send-app"],
        ["ip", "app"],
    )


def test_a_refusal_never_echoes_text_that_cannot_be_sent(client):
    relay = Mock()
    web = client(relay=relay)
    spend = web.post("/jobs", content='{"to": "shop", "name": "n", "spend": {"\\ud800": "x"}}', headers=JSON)
    unknown = web.post("/jobs", content='{"to": "shop", "name": "n", "k\\ud800": 1, "app": "crm"}', headers=JSON)
    assert [problem["loc"] for problem in shown(spend)["detail"]] == [["body", "spend", "\ufffd" * 3]]
    assert shown(unknown) == {"detail": "Unknown fields: app, k\\ud800."}
    assert relay.mock_calls == []


def test_an_unknown_field_is_refused_only_once_the_caller_is_counted(client):
    relay = Mock()
    web = client(relay=relay, throttle=Limited(42))
    page = web.post("/jobs", json=JOB | {"sender": "shop"})
    assert (page.status_code, shown(page)) == (429, {"detail": "Too many requests."})


DEEP = "[" * 5000 + "]" * 5000


@pytest.mark.parametrize("method, path, body, name, result", EVERY_ROUTE)
def test_a_body_too_deep_to_read_is_a_client_error(client, method, path, body, name, result):
    relay = Mock(**{f"{name}.return_value": result})
    page = client(relay=relay).request(method.upper(), path, content=DEEP, headers=JSON)
    assert page.status_code < 500
    assert (relay.mock_calls == []) is (method != "get")
