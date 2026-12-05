"""Use case: an app registers itself."""

import pytest

from app.kernel.errors import Unavailable
from app.modules.apps.application.services.registration_service import NAMES_AND_TITLES
from app.modules.apps.contract import Invalid, IssueToken, Register, Registered, Taken, TokenInvalid, Unreachable
from app.modules.apps.domain.published import Branding, Endpoint
from tests.fakes.apps import FakeAppRepo, FakeIdentity, FakePermissionModel
from tests.fakes.locks import FakeLocks
from tests.modules.apps.application.helpers import an_app, another_app, controller
from tests.modules.apps.builders import BILLING, a_branding, a_definition, a_relay

OPEN_REDIRECT = a_definition(redirect_uris=("http://billing.example.com/callback",))


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param({}, Register("good", a_definition()), Registered(BILLING, "secret"), id="a valid token and definition register"),
        pytest.param({}, Register("wrong", a_definition()), TokenInvalid(), id="an unknown token is refused"),
        pytest.param({}, Register("good", a_definition(name="reports")), TokenInvalid(), id="a token issued for another name is refused"),
        pytest.param(
            {},
            Register("good", OPEN_REDIRECT),
            Invalid("http://billing.example.com/callback is not an allowed address: use HTTPS, without wildcards or fragments."),
            id="a plain HTTP redirect is invalid",
        ),
        pytest.param({}, Register("good", a_relay()), Registered(BILLING, "secret"), id="endpoints, accepts and publishes register"),
        pytest.param(
            dict(allow_local_callbacks=True),
            Register("good", a_relay(endpoints={"jobs": Endpoint("http://billing:9100/hooks")})),
            Registered(BILLING, "secret"),
            id="a plain HTTP endpoint on any host registers where local callbacks are allowed",
        ),
        pytest.param(dict(apps=[an_app()]), Register("good", a_definition()), Taken(), id="a registered name is taken"),
        pytest.param(
            {}, Register("good", a_definition(branding=a_branding())), Registered(BILLING, "secret"), id="a branded app registers"
        ),
        pytest.param(
            dict(apps=[another_app()]),
            Register("good", a_definition(branding=Branding(title="REPORTS"))),
            Invalid("The title 'REPORTS' is another app's name or title."),
            id="a title that is another app's name is invalid",
        ),
        pytest.param(
            dict(apps=[another_app("Monthly reports")]),
            Register("good", a_definition(branding=Branding(title="monthly Reports"))),
            Invalid("The title 'monthly Reports' is another app's name or title."),
            id="a title that is another app's title is invalid",
        ),
        pytest.param(
            dict(apps=[another_app("Billing")]),
            Register("good", a_definition()),
            Invalid("The name 'billing' is another app's title."),
            id="a name that is another app's title is invalid",
        ),
        pytest.param(
            dict(apps=[another_app()]),
            Register("wrong", a_definition(branding=Branding(title="REPORTS"))),
            TokenInvalid(),
            id="without a good token nobody learns that a title is another app's name",
        ),
        pytest.param(
            dict(apps=[another_app("Monthly reports")]),
            Register("wrong", a_definition(branding=Branding(title="monthly Reports"))),
            TokenInvalid(),
            id="without a good token nobody learns that a title is another app's title",
        ),
        pytest.param(
            dict(apps=[another_app("Billing")]),
            Register("wrong", a_definition()),
            TokenInvalid(),
            id="without a good token nobody learns that a name is another app's title",
        ),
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
        pytest.param(
            dict(identity=FakeIdentity(down=True)),
            Register("good", a_definition()),
            Unreachable(),
            id="an identity system that is down fails the registration",
        ),
        pytest.param(
            dict(identity=FakeIdentity(scope_fails=True)),
            Register("good", a_definition()),
            Unreachable(),
            id="the scope cannot be made",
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


def test_a_registration_makes_the_apps_callback_scope():
    identity = FakeIdentity()
    assert controller(identity=identity).register(Register("good", a_definition())) == Registered(BILLING, "secret")
    assert identity.scopes == {"billing"}


def test_a_registration_that_fails_after_the_scope_was_made_removes_it():
    """INV-06: nothing a failed registration made stays."""
    identity, seen = FakeIdentity(), []

    class SeesTheScope(FakePermissionModel):
        def create(self, definition):
            seen.append(set(identity.scopes))
            raise Unavailable()

    assert controller(identity=identity, models=SeesTheScope()).register(Register("good", a_definition())) == Unreachable()
    assert (seen, identity.scopes, identity.clients) == ([{"billing"}], set(), {})


def test_the_scope_cannot_be_made_leaves_no_app_and_the_token_unused():
    repo, identity = FakeAppRepo(), FakeIdentity(scope_fails=True)
    apps = controller(repo=repo, identity=identity)
    assert apps.register(Register("good", a_definition())) == Unreachable()
    assert (repo.apps, identity.clients, identity.scopes) == ({}, {}, set())
    identity.scope_fails = False
    assert apps.register(Register("good", a_definition())) == Registered(BILLING, "secret")


class UnremovableScopes(FakeIdentity):
    def remove_callback_scope(self, name):
        raise Unavailable()


def test_a_scope_that_cannot_be_removed_still_lets_the_client_and_store_go():
    identity, models = UnremovableScopes(), FakePermissionModel()
    assert controller(repo=UnsavableApps(), identity=identity, models=models).register(Register("good", a_definition())) == Unreachable()
    assert (identity.clients, models.stores, identity.scopes) == ({}, set(), {"billing"})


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


def test_a_name_found_taken_frees_its_token():
    repo = FakeAppRepo([an_app()])
    apps = controller(repo=repo)
    assert apps.register(Register("good", a_definition())) == Taken()
    del repo.apps[BILLING]
    assert apps.register(Register("good", a_definition())) == Registered(BILLING, "secret")


class UndeletableClients(FakeIdentity):
    def delete(self, client_uuid):
        raise Unavailable()


def test_a_clean_up_that_fails_too_frees_the_token_but_leaves_the_name_taken():
    identity, models = UndeletableClients(), FakePermissionModel(down=True)
    apps = controller(identity=identity, models=models)
    assert apps.register(Register("good", a_definition())) == Unreachable()
    assert identity.clients == {"uuid-billing": True}
    models.down = False
    assert apps.register(Register("good", a_definition())) == Taken()


def test_a_title_refused_leaves_the_token_usable():
    apps = controller(apps=[another_app("Monthly reports")])
    titled = a_definition(branding=Branding(title="Monthly Reports"))
    assert apps.register(Register("good", titled)) == Invalid("The title 'Monthly Reports' is another app's name or title.")
    assert apps.register(Register("good", a_definition())) == Registered(BILLING, "secret")


class TitledWhileMade(FakeIdentity):
    """While the first client is made, another app takes `title`, as a registration or an update at the same moment would."""

    def __init__(self, repo, title):
        super().__init__()
        self.repo, self.title = repo, title

    def create(self, definition):
        credentials = super().create(definition)
        if self.title:
            self.repo.apps[another_app().id] = another_app(self.title)
        self.title = None
        return credentials


@pytest.mark.parametrize(
    "title, definition, then",
    [
        pytest.param(
            "Monthly reports",
            a_definition(branding=Branding(title="Monthly Reports")),
            Invalid("The title 'Monthly Reports' is another app's name or title."),
            id="the same title",
        ),
        pytest.param("Billing", a_definition(), Invalid("The name 'billing' is another app's title."), id="a title equal to the name"),
    ],
)
def test_a_name_or_title_taken_while_the_app_was_made_is_refused_and_undone(title, definition, then):
    repo, models = FakeAppRepo(), FakePermissionModel()
    identity = TitledWhileMade(repo, title)
    apps = controller(repo=repo, identity=identity, models=models)
    assert apps.register(Register("good", definition)) == then
    assert (BILLING in repo.apps, identity.clients, models.stores) == (False, {}, set())
    del repo.apps[another_app().id]
    assert apps.register(Register("good", a_definition())) == Registered(BILLING, "secret")


def test_names_and_titles_are_compared_and_the_app_saved_under_the_shared_lock_and_nothing_slow_is_under_it():
    locks, seen = FakeLocks(), []

    class Watched(FakeAppRepo):
        def names_and_titles(self):
            seen.append(("compare", frozenset(locks.held)))
            return super().names_and_titles()

        def save(self, app):
            seen.append(("save", frozenset(locks.held)))
            super().save(app)

    class WatchedIdentity(FakeIdentity):
        def create(self, definition):
            seen.append(("keycloak", frozenset(locks.held)))
            return super().create(definition)

    class WatchedModels(FakePermissionModel):
        def create(self, definition):
            seen.append(("openfga", frozenset(locks.held)))
            return super().create(definition)

    apps = controller(repo=Watched(), identity=WatchedIdentity(), models=WatchedModels(), locks=locks)
    assert apps.register(Register("good", a_definition(branding=a_branding()))) == Registered(BILLING, "secret")
    shared = frozenset({NAMES_AND_TITLES})
    assert seen[-3:] == [("openfga", frozenset()), ("compare", shared), ("save", shared)]
    assert ("keycloak", frozenset()) in seen and locks.taken == [NAMES_AND_TITLES]
    assert isinstance(apps.issue_token(IssueToken(NAMES_AND_TITLES)), Invalid), "no app's own lock is the shared one"
