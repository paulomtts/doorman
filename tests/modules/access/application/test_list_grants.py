"""Use case: an app lists every grant on its items."""

import pytest

from app.modules.access.contract import GrantsListed, GrantView, ListGrants, Rejected, Resource
from tests.fakes.access import FakeRecords
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, a_catalog, a_grant

REPORT = a_grant(resource=Resource("report", "1"), role="viewer")


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(grants=[REPORT, a_grant()]),
            ListGrants("billing"),
            GrantsListed((GrantView("invoice", "123", ANA, "editor"), GrantView("report", "1", ANA, "viewer"))),
            id="every grant is listed in order of item, whatever order they are stored in",
        ),
        pytest.param({}, ListGrants("billing"), GrantsListed(()), id="an app without grants lists none"),
        pytest.param({}, ListGrants("reports"), Rejected("The app does not exist."), id="an unknown app is rejected"),
        pytest.param(
            dict(catalogs=[a_catalog(disabled=True)]),
            ListGrants("billing"),
            Rejected("The app is disabled."),
            id="a disabled app is rejected",
        ),
    ],
)
def test_list_grants(given, when, then):
    assert controller(**given).list_grants(when) == then


class Unreadable(FakeRecords):
    def every_grant(self, app):
        raise RuntimeError("the database is down")


def test_grants_that_cannot_be_read_are_an_error_not_an_empty_list():
    with pytest.raises(RuntimeError):
        controller(records=Unreadable()).list_grants(ListGrants("billing"))
