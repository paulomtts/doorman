import asyncio
from unittest.mock import Mock

import pytest

from app.modules.apps.contract import Admitted, AppId, Limited, Passed, Refused
from app.modules.logs.contract import Invalid, PushLogs, Stored, TooLarge, Unreachable
from app.modules.logs.contract import Limited as LogsLimited
from app.modules.logs.contract import Refused as LogsRefused
from app.web.routes import logs as log_routes

ALLOY = {"Content-Type": "application/x-protobuf", "Content-Encoding": "snappy"}
MOST_BODY = 2 * 1024 * 1024


def pushing(client, result=Stored(1), **answers):
    logs = Mock(push=Mock(return_value=result))
    return client(intake=logs, **answers), logs


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Invalid("A line is longer than 256000 bytes."), "A line is longer than 256000 bytes.", id="invalid"),
        pytest.param(TooLarge(), "too large", id="too large once unpacked"),
        pytest.param(Unreachable(), "unavailable", id="the store is down"),
        pytest.param(LogsRefused(), "not a registered, enabled app", id="an app disabled or cut off since its token was checked"),
    ],
)
def test_pushing_logs(client, result, shown):
    web, _ = pushing(client, result)
    assert shown in web.post("/logs", content=b"batch", headers=ALLOY).text


def test_a_push_past_the_app_s_data_for_the_minute_is_told_when_to_come_back(client):
    web, _ = pushing(client, LogsLimited(30))
    page = web.post("/logs", content=b"batch", headers=ALLOY)
    assert ("Too many log lines" in page.text, page.headers["Retry-After"]) == (True, "30")


def test_a_stored_batch_shows_nothing(client):
    web, _ = pushing(client, Stored(2))
    assert web.post("/logs", content=b"batch", headers=ALLOY).text == ""


def test_the_batch_is_pushed_as_sent_for_the_app_the_token_names(client):
    web, logs = pushing(client, authenticate=Admitted(AppId("billing"), 1_767_225_601))
    web.post("/logs", content=b"batch", headers=ALLOY | {"X-Scope-OrgID": "reports"})
    logs.push.assert_called_once_with(PushLogs("billing", b"batch", 1_767_225_601))


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({"Content-Type": "application/json"}, id="JSON"),
        pytest.param({"Content-Type": "application/x-protobuf", "Content-Encoding": "gzip"}, id="gzip"),
        pytest.param({}, id="no type"),
    ],
)
def test_only_what_alloy_sends_is_taken(client, headers):
    web, logs = pushing(client)
    assert "snappy-compressed protobuf" in web.post("/logs", content=b"batch", headers=headers).text
    assert logs.push.called is False


@pytest.mark.parametrize(
    "content",
    [
        pytest.param(b"x" * (MOST_BODY + 1), id="a body over two megabytes"),
        pytest.param(iter([b"x" * MOST_BODY, b"x"]), id="a body sent in pieces, without a length"),
    ],
)
def test_a_body_too_large_is_refused_before_it_is_read(client, content):
    web, logs = pushing(client)
    assert "too large" in web.post("/logs", content=content, headers=ALLOY).text
    assert logs.push.called is False


@pytest.mark.parametrize(
    "answers, shown",
    [
        pytest.param(dict(authenticate=Refused()), "not a registered, enabled app", id="a refused app"),
        pytest.param(dict(throttle=Limited(60)), "Too many requests", id="a limited app"),
    ],
)
def test_a_caller_that_may_not_push_is_told_why_and_nothing_is_read(client, answers, shown):
    web, logs = pushing(client, **answers)
    assert shown in web.post("/logs", content=b"batch", headers=ALLOY).text
    assert logs.push.called is False


def test_log_pushes_are_counted_apart_from_checks_and_changes(client):
    web, _ = pushing(client, throttle=Passed())
    web.post("/logs", content=b"batch", headers=ALLOY)
    assert {call.args[0].key.split(":")[0] for call in web.app.state.apps.throttle.call_args_list} == {"logs-ip", "logs-app"}


@pytest.fixture(autouse=True)
def places(monkeypatch):
    monkeypatch.setattr(log_routes, "PUSHING", log_routes.InFlight(3, 2))


@pytest.mark.parametrize(
    "busy, app",
    [
        pytest.param({"reports": 2, "audit": 1}, "billing", id="every place is taken"),
        pytest.param({"billing": 2}, "billing", id="the app holds both its places"),
    ],
)
def test_a_push_is_turned_away_before_its_body_is_read_when_no_place_is_free(client, busy, app):
    web, logs = pushing(client, authenticate=Admitted(AppId(app)))
    log_routes.PUSHING.apps.update(busy)
    page = web.post("/logs", content=b"x" * (MOST_BODY + 1), headers=ALLOY)
    assert "Too many log pushes at once" in page.text and page.headers["Retry-After"] == "1"
    assert logs.push.called is False


def test_an_app_holding_its_places_leaves_the_others_theirs(client):
    web, logs = pushing(client, authenticate=Admitted(AppId("reports")))
    log_routes.PUSHING.apps.update({"billing": 2})
    web.post("/logs", content=b"batch", headers=ALLOY)
    assert logs.push.called is True


def test_a_push_holds_its_place_while_the_store_works_and_frees_it_after(client):
    seen = []
    web, _ = pushing(client)
    web.app.state.logs.push.side_effect = lambda command: seen.append(dict(log_routes.PUSHING.apps)) or Stored(1)
    web.post("/logs", content=b"batch", headers=ALLOY)
    assert (seen, log_routes.PUSHING.apps) == ([{"billing": 1}], {})


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(Unreachable(), id="the store is down"),
        pytest.param(TooLarge(), id="the batch is too large"),
    ],
)
def test_a_finished_push_frees_its_place_whatever_the_answer(client, result):
    web, _ = pushing(client, result)
    web.post("/logs", content=b"batch", headers=ALLOY)
    assert log_routes.PUSHING.apps == {}


def test_a_push_that_fails_unexpectedly_frees_its_place(client):
    web, _ = pushing(client)
    web.app.state.logs.push.side_effect = RuntimeError("boom")
    with pytest.raises(RuntimeError):
        web.post("/logs", content=b"batch", headers=ALLOY)
    assert log_routes.PUSHING.apps == {}


def sent_slowly(app):
    """Drives the app as a server would, with a sender that sends ten bytes, one every tenth of a second."""
    sent, pieces = [], iter(range(10))

    async def receive():
        await asyncio.sleep(0.1)
        return {"type": "http.request", "body": b"a", "more_body": next(pieces) < 9}

    async def send(message):
        sent.append(message)

    headers = [(b"content-type", b"application/x-protobuf"), (b"authorization", b"Bearer token")]
    scope = {"type": "http", "method": "POST", "path": "/logs", "headers": headers, "query_string": b"", "client": ("10.0.0.1", 1)}
    asyncio.run(app(scope | {"http_version": "1.1", "scheme": "http", "root_path": "", "server": ("doorman", 80)}, receive, send))
    return b"".join(message.get("body", b"") for message in sent).decode()


def test_a_body_sent_too_slowly_is_refused_and_frees_its_place(client, monkeypatch):
    monkeypatch.setattr(log_routes, "READING", 0.3)
    web, logs = pushing(client)
    assert "took too long" in sent_slowly(web.app)
    assert (logs.push.called, log_routes.PUSHING.apps) == (False, {})
