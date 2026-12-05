"""Use case: an app reads back its own definition."""

import pytest

from app.modules.apps.contract import DefinitionRead, Missing, ReadDefinition, Refused, Unreachable, Update, Updated
from tests.fakes.apps import FakeAppRepo, FakeIdentity
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING, SECOND, a_definition

ONLY_VIEWER = a_definition(roles={"viewer": ("invoice:view",)}, home_url="https://billing.example.com/")


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(apps=[an_app(ONLY_VIEWER)]),
            ReadDefinition(BILLING, SECOND),
            DefinitionRead(ONLY_VIEWER),
            id="an app reads what it last registered or updated",
        ),
        pytest.param({}, ReadDefinition(BILLING, SECOND), Missing(), id="an unknown app is missing"),
        pytest.param(dict(apps=[an_app(disabled=True)]), ReadDefinition(BILLING, SECOND), Refused(), id="a disabled app is refused"),
        pytest.param(
            dict(apps=[an_app(cut_off=SECOND)]),
            ReadDefinition(BILLING, SECOND),
            Refused(),
            id="a token from the second of the app's cut-off is refused",
        ),
        pytest.param(
            dict(apps=[an_app(cut_off=SECOND)]),
            ReadDefinition(BILLING, SECOND + 1),
            DefinitionRead(a_definition()),
            id="a token from after the cut-off reads it",
        ),
    ],
)
def test_read_definition(given, when, then):
    assert controller(**given).read_definition(when) == then


def test_an_update_that_succeeded_is_read_back_and_one_that_failed_is_not():
    repo = FakeAppRepo([an_app()])
    assert controller(repo=repo).update(Update(BILLING, ONLY_VIEWER, SECOND)) == Updated()
    assert controller(repo=repo).read_definition(ReadDefinition(BILLING, SECOND)) == DefinitionRead(ONLY_VIEWER)
    failed = controller(repo=repo, identity=FakeIdentity(down=True)).update(Update(BILLING, a_definition(), SECOND))
    assert failed == Unreachable()
    assert controller(repo=repo).read_definition(ReadDefinition(BILLING, SECOND)) == DefinitionRead(ONLY_VIEWER)


def test_an_app_reads_only_its_own_definition():
    reports = an_app(a_definition(name="reports"))
    reports.id = "reports"
    apps = controller(apps=[an_app(), reports])
    assert apps.read_definition(ReadDefinition(BILLING, SECOND)) == DefinitionRead(a_definition())
