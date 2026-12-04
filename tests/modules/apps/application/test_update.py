"""Use case: a registered app changes its definition."""

import pytest

from app.modules.apps.contract import InUse, Invalid, Missing, Unreachable, Update, Updated
from tests.fakes.apps import FakeAppRepo, FakeIdentity, FakePermissionModel, FakeUsage
from tests.fakes.locks import FakeLocks
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING, a_definition

ONLY_VIEWER = a_definition(roles={"viewer": ("invoice:view",)})


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(apps=[an_app()]), Update(BILLING, ONLY_VIEWER), Updated(), id="an unused role can be removed"),
        pytest.param({}, Update(BILLING, a_definition()), Missing(), id="an unknown app is missing"),
        pytest.param(
            dict(apps=[an_app()]),
            Update(BILLING, a_definition(redirect_uris=("http://billing.example.com/cb",))),
            Invalid("http://billing.example.com/cb is not an allowed address: use HTTPS, without wildcards or fragments."),
            id="an update cannot add a plain HTTP redirect",
        ),
        pytest.param(
            dict(apps=[an_app()]),
            Update(BILLING, a_definition(name="reports")),
            Invalid("An app cannot change its name."),
            id="the name cannot change",
        ),
        pytest.param(
            dict(apps=[an_app()], identity=FakeIdentity(held=["editor"])),
            Update(BILLING, ONLY_VIEWER),
            InUse("Still in use: role 'editor' is held by people."),
            id="a role someone holds cannot be removed",
        ),
        pytest.param(
            dict(apps=[an_app()], usage=FakeUsage(granted=[("invoice", "editor")])),
            Update(BILLING, ONLY_VIEWER),
            InUse("Still in use: role 'editor' is granted on 'invoice' items."),
            id="a granted role cannot be removed",
        ),
        pytest.param(
            dict(apps=[an_app()], usage=FakeUsage(types=["invoice"])),
            Update(BILLING, a_definition(resource_types={}, roles={})),
            InUse("Still in use: resource type 'invoice' has resources."),
            id="a type with resources cannot be removed",
        ),
        pytest.param(
            dict(apps=[an_app()], identity=FakeIdentity(down=True)),
            Update(BILLING, a_definition()),
            Unreachable(),
            id="an identity system that is down fails the update",
        ),
    ],
)
def test_update(given, when, then):
    assert controller(**given).update(when) == then


def test_an_update_is_sent_to_the_identity_system_and_kept():
    repo, identity, locks = FakeAppRepo([an_app()]), FakeIdentity(), FakeLocks()
    controller(repo=repo, identity=identity, locks=locks).update(Update(BILLING, ONLY_VIEWER))
    assert identity.updated == [("uuid-billing", ONLY_VIEWER)]
    assert (repo.get(BILLING).definition, repo.get(BILLING).model_id, repo.get(BILLING).disabled) == (ONLY_VIEWER, "model-2", False)
    assert locks.taken == ["billing"]


def test_a_refused_update_writes_no_permission_model():
    models = FakePermissionModel()
    controller(apps=[an_app()], models=models).update(Update(BILLING, a_definition(name="reports")))
    assert models.replaced == []
