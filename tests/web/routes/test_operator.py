from datetime import UTC, datetime

import pytest

from app.modules.apps.contract import AppId, Invalid, Issued, IssueToken, Missing, Renewed, Switched, Taken, Unreachable


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Issued("tok", datetime(2026, 1, 2, tzinfo=UTC)), '"expires_at":"2026-01-02T00:00:00Z"', id="a token and its expiry"),
        pytest.param(Invalid("Bad name."), "Bad name.", id="a name that gets no token"),
        pytest.param(Taken(), "That app name is already taken.", id="a name already registered gets no token"),
        pytest.param(
            Taken("The name is the title of the app 'reports'."), "the title of the app 'reports'", id="the reason a name is taken"
        ),
    ],
)
def test_issuing_a_token(client, result, shown):
    assert shown in client(issue_token=result).post("/registration-tokens", json={"name": "billing"}).text


def test_a_token_is_asked_for_one_name(client):
    web = client(issue_token=Issued("tok", datetime(2026, 1, 2, tzinfo=UTC)))
    web.post("/registration-tokens", json={"name": "billing"})
    unnamed = web.post("/registration-tokens", json={})
    web.app.state.apps.issue_token.assert_called_once_with(IssueToken(AppId("billing")))
    assert "name" in unnamed.text


@pytest.mark.parametrize(
    "path, result, shown",
    [
        pytest.param("/apps/billing/disable", Switched(False), '"enabled":false', id="a disabled app"),
        pytest.param("/apps/billing/enable", Switched(True), '"enabled":true', id="an enabled app"),
        pytest.param("/apps/billing/disable", Missing(), "does not exist", id="an unknown app"),
        pytest.param("/apps/billing/disable", Unreachable(), "unavailable", id="a dependency down"),
    ],
)
def test_switching_an_app(client, path, result, shown):
    assert shown in client(set_enabled=result).post(path).text


@pytest.mark.parametrize(
    "result, shown",
    [
        pytest.param(Renewed("next"), '"client_secret":"next"', id="a new secret"),
        pytest.param(Missing(), "does not exist", id="an unknown app"),
        pytest.param(Unreachable(), "unavailable", id="a dependency down"),
    ],
)
def test_renewing_a_secret(client, result, shown):
    assert shown in client(renew_secret=result).post("/apps/billing/secret").text
