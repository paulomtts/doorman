"""Use case: an app registers itself."""

import pytest

from app.kernel.errors import Unavailable
from app.modules.apps.contract import Invalid, Register, Registered, Taken, TokenInvalid, Unreachable
from tests.fakes.apps import FakeAppRepo, FakeIdentity, FakePermissionModel
from tests.modules.apps.application.helpers import an_app, controller
from tests.modules.apps.builders import BILLING, a_definition

OPEN_REDIRECT = a_definition(redirect_uris=("http://billing.example.com/callback",))


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param({}, Register("good", a_definition()), Registered(BILLING, "secret"), id="a valid token and definition register"),
        pytest.param({}, Register("wrong", a_definition()), TokenInvalid(), id="an unknown token is refused"),
        pytest.param(
            {},
            Register("good", OPEN_REDIRECT),
            Invalid("http://billing.example.com/callback is not an allowed address: use HTTPS, without wildcards or fragments."),
            id="a plain HTTP redirect is invalid",
        ),
        pytest.param(dict(apps=[an_app()]), Register("good", a_definition()), Taken(), id="a registered name is taken"),
        pytest.param(
            dict(identity=FakeIdentity(taken=["billing"])),
            Register("good", a_definition()),
            Taken(),
            id="a name the identity system holds is taken",
        ),
        pytest.param(
            dict(models=FakePermissionModel(down=True)),
            Register("good", a_definition()),
            Unreachable(),
            id="a permission store that is down fails the registration",
        ),
    ],
)
def test_register(given, when, then):
    assert controller(**given).register(when) == then


def test_a_failed_registration_removes_what_it_made_and_frees_the_token():
    identity, models = FakeIdentity(), FakePermissionModel(down=True)
    apps = controller(identity=identity, models=models)
    assert apps.register(Register("good", a_definition())) == Unreachable()
    assert identity.clients == {}
    models.down = False
    assert apps.register(Register("good", a_definition())) == Registered(BILLING, "secret")


class UnsavableApps(FakeAppRepo):
    def save(self, app):
        raise Unavailable()


class UndeletableStores(FakePermissionModel):
    def delete(self, store_id):
        raise Unavailable()


@pytest.mark.parametrize(
    "models",
    [pytest.param(FakePermissionModel(), id="the store is removed too"), pytest.param(UndeletableStores(), id="even if the store stays")],
)
def test_an_app_that_cannot_be_stored_frees_its_name(models):
    identity = FakeIdentity()
    assert controller(repo=UnsavableApps(), identity=identity, models=models).register(Register("good", a_definition())) == Unreachable()
    assert identity.clients == {}
    assert models.stores == (set() if type(models) is FakePermissionModel else {"store"})
