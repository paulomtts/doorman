"""Use case: a registered app changes its definition."""

import pytest

from app.kernel.errors import Unavailable
from app.modules.apps.application.services.registration_service import NAMES_AND_TITLES
from app.modules.apps.contract import InUse, Invalid, Missing, Refused, Unreachable, Update, Updated
from app.modules.apps.domain.published import Accept, Branding, Endpoint
from tests.fakes.apps import FakeAppRepo, FakeIdentity, FakePermissionModel, FakeUsage
from tests.fakes.locks import FakeLocks
from tests.modules.apps.application.helpers import an_app, another_app, controller
from tests.modules.apps.builders import BILLING, SECOND, a_branding, a_definition, a_relay

ONLY_VIEWER = a_definition(roles={"viewer": ("invoice:view",)})


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(apps=[an_app()]), Update(BILLING, ONLY_VIEWER), Updated(), id="an unused role can be removed"),
        pytest.param(dict(apps=[an_app()]), Update(BILLING, a_definition(branding=a_branding())), Updated(), id="branding can be added"),
        pytest.param(
            dict(apps=[an_app(a_definition(branding=a_branding())), another_app("Reports")]),
            Update(BILLING, a_definition(branding=a_branding(title="Billing"))),
            Updated(),
            id="an app keeps its own title",
        ),
        pytest.param(
            dict(apps=[an_app(), another_app("Monthly reports")]),
            Update(BILLING, a_definition(branding=Branding(title="Monthly Reports"))),
            Invalid("The title 'Monthly Reports' is another app's name or title."),
            id="an update cannot take another app's title",
        ),
        pytest.param(
            dict(apps=[an_app(a_relay())]),
            Update(BILLING, a_relay(endpoints={"other": Endpoint("https://billing.example.com/other")})),
            Invalid("The job 'print-label' names the endpoint 'jobs', which is not declared."),
            id="an update that removes an endpoint an accept still names is invalid",
        ),
        pytest.param(
            dict(apps=[an_app(a_relay(accepts={"print-label": Accept("jobs", ("crm",)), "refund": Accept("jobs")}))]),
            Update(BILLING, a_relay(accepts={"print-label": Accept("jobs")}, publishes={})),
            Updated(),
            id="an update that removes a job name, an event or a listed app is taken",
        ),
        pytest.param(
            dict(apps=[an_app()], allow_local_callbacks=True),
            Update(BILLING, a_relay(endpoints={"jobs": Endpoint("http://billing:9100/hooks")})),
            Updated(),
            id="a plain HTTP endpoint on any host is taken where local callbacks are allowed",
        ),
        pytest.param(
            dict(apps=[an_app()]),
            Update(BILLING, a_relay(endpoints={"jobs": Endpoint("http://billing:9100/hooks")})),
            Invalid("The endpoint 'jobs' is not an allowed address: use HTTPS on a public name, without wildcards or fragments."),
            id="a plain HTTP endpoint is invalid elsewhere",
        ),
        pytest.param({}, Update(BILLING, a_definition()), Missing(), id="an unknown app is missing"),
        pytest.param(dict(apps=[an_app(disabled=True)]), Update(BILLING, ONLY_VIEWER), Refused(), id="a disabled app is refused"),
        pytest.param(
            dict(apps=[an_app(cut_off=SECOND)]),
            Update(BILLING, ONLY_VIEWER, issued_at=SECOND),
            Refused(),
            id="a token from the second of the app's cut-off is refused",
        ),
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
        pytest.param(
            dict(apps=[an_app()], models=FakePermissionModel(down=True)),
            Update(BILLING, ONLY_VIEWER),
            Unreachable(),
            id="a permission store that is down fails the update",
        ),
        pytest.param(dict(apps=[an_app()], locks=FakeLocks(busy=True)), Update(BILLING, ONLY_VIEWER), Unreachable(), id="a busy lock"),
        pytest.param(
            dict(apps=[an_app()], identity=FakeIdentity(held=["editor"])),
            Update(BILLING, a_definition(roles={"viewer": ("invoice:view",), "editor": ("invoice:view",)})),
            Updated(),
            id="a role people hold may lose a permission, as the owner decided",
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


def test_an_update_waiting_for_the_lock_does_not_land_after_a_disable():
    repo, identity = FakeAppRepo([an_app()]), FakeIdentity()

    class DisabledWhileWaiting(FakeLocks):
        def hold(self, key):
            repo.disable(BILLING)
            return super().hold(key)

    assert controller(repo=repo, identity=identity, locks=DisabledWhileWaiting()).update(Update(BILLING, ONLY_VIEWER)) == Refused()
    assert (identity.updated, repo.get(BILLING).definition) == ([], a_definition())


def test_an_update_on_a_token_cut_off_while_it_waited_does_not_land():
    repo, identity = FakeAppRepo([an_app()]), FakeIdentity()

    class RenewedWhileWaiting(FakeLocks):
        def hold(self, key):
            repo.set_cut_off(BILLING, SECOND)
            return super().hold(key)

    update = Update(BILLING, ONLY_VIEWER, issued_at=SECOND)
    assert controller(repo=repo, identity=identity, locks=RenewedWhileWaiting()).update(update) == Refused()
    assert (identity.updated, repo.get(BILLING).definition) == ([], a_definition())


def test_an_update_on_a_token_from_after_the_cut_off_lands():
    apps = controller(apps=[an_app(cut_off=SECOND)])
    assert apps.update(Update(BILLING, ONLY_VIEWER, issued_at=SECOND + 1)) == Updated()


def test_an_update_the_permission_store_refuses_changes_nothing_else():
    repo, identity = FakeAppRepo([an_app()]), FakeIdentity()
    controller(repo=repo, identity=identity, models=FakePermissionModel(down=True)).update(Update(BILLING, ONLY_VIEWER))
    assert (identity.updated, repo.get(BILLING).definition, repo.get(BILLING).model_id) == ([], a_definition(), "model-1")


class FailsWhenChanged(FakeIdentity):
    """Answers who holds roles, then fails to change the client until `fixed`."""

    fixed = False

    def update(self, client_uuid, definition):
        if not self.fixed:
            raise Unavailable()
        super().update(client_uuid, definition)


def test_an_update_the_identity_system_fails_keeps_the_old_definition_until_sent_again():
    repo, identity, models = FakeAppRepo([an_app()]), FailsWhenChanged(), FakePermissionModel()
    apps = controller(repo=repo, identity=identity, models=models)
    assert apps.update(Update(BILLING, ONLY_VIEWER)) == Unreachable()
    assert (repo.get(BILLING).definition, repo.get(BILLING).model_id, len(models.replaced)) == (a_definition(), "model-1", 1)
    identity.fixed = True
    assert apps.update(Update(BILLING, ONLY_VIEWER)) == Updated()
    assert (repo.get(BILLING).definition, identity.updated) == (ONLY_VIEWER, [("uuid-billing", ONLY_VIEWER)])


class TitledWhileChanged(FakeIdentity):
    """While the client is changed, another app takes `title`, as an update or a registration at the same moment would."""

    def __init__(self, repo, title):
        super().__init__()
        self.repo, self.title = repo, title

    def update(self, client_uuid, definition):
        super().update(client_uuid, definition)
        self.repo.apps[another_app().id] = another_app(self.title)


def test_a_title_taken_while_the_client_was_changed_is_refused_and_the_client_given_back_its_old_definition():
    repo = FakeAppRepo([an_app()])
    identity = TitledWhileChanged(repo, "Monthly reports")
    titled = a_definition(branding=Branding(title="Monthly Reports"))
    then = controller(repo=repo, identity=identity).update(Update(BILLING, titled))
    assert then == Invalid("The title 'Monthly Reports' is another app's name or title.")
    assert repo.get(BILLING).definition == a_definition()
    assert identity.updated == [("uuid-billing", titled), ("uuid-billing", a_definition())]


def test_a_title_is_compared_and_saved_under_the_shared_lock_and_nothing_slow_is_under_it():
    locks, seen = FakeLocks(), []

    class Watched(FakeAppRepo):
        def names_and_titles(self):
            seen.append(("compare", frozenset(locks.held)))
            return super().names_and_titles()

        def save(self, app):
            seen.append(("save", frozenset(locks.held)))
            super().save(app)

    class WatchedIdentity(FakeIdentity):
        def update(self, client_uuid, definition):
            seen.append(("keycloak", frozenset(locks.held)))
            super().update(client_uuid, definition)

    repo = Watched([an_app(), another_app("Reports")])
    titled = a_definition(branding=a_branding())
    assert controller(repo=repo, identity=WatchedIdentity(), locks=locks).update(Update(BILLING, titled)) == Updated()
    own, both = frozenset({BILLING}), frozenset({BILLING, NAMES_AND_TITLES})
    assert seen[-3:] == [("keycloak", own), ("compare", both), ("save", both)]
    assert locks.taken == [BILLING, NAMES_AND_TITLES]


def test_a_refused_title_is_given_back_in_keycloak_even_when_the_shared_lock_cannot_be_had():
    identity = FakeIdentity()

    class SharedBusy(FakeLocks):
        def hold(self, key):
            if key == NAMES_AND_TITLES:
                raise Unavailable()
            return super().hold(key)

    repo = FakeAppRepo([an_app()])
    titled = a_definition(branding=a_branding())
    assert controller(repo=repo, identity=identity, locks=SharedBusy()).update(Update(BILLING, titled)) == Unreachable()
    assert repo.get(BILLING).definition == a_definition()
    assert identity.updated == [("uuid-billing", titled), ("uuid-billing", a_definition())]
