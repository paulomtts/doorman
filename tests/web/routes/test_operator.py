from datetime import UTC, datetime

import pytest

from app.modules.apps.contract import Issued, Missing, Renewed, Switched, Unreachable


def test_an_issued_token_is_shown_with_its_expiry(client):
    page = client(issue_token=Issued("tok", datetime(2026, 1, 2, tzinfo=UTC))).post("/registration-tokens")
    assert page.json() == {"token": "tok", "expires_at": "2026-01-02T00:00:00Z"}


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
