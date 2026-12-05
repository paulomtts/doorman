"""Use case: an operator issues a registration token for one app name."""

import pytest

from app.modules.apps.contract import Invalid, Issued, IssueToken, Register, Registered, Taken, TokenInvalid, Update, Updated
from app.modules.apps.domain.app import App
from tests.fakes.apps import FakeIdentity, FakeTokenRepo
from tests.modules.apps.application.helpers import an_app, another_app, controller
from tests.modules.apps.builders import LATER, a_definition

BAD_NAME = (
    "The name must be 2 to 40 lowercase letters, digits or hyphens, and not start with: "
    "doorman, grafana, account, admin-cli, broker, realm-management, security-admin-console."
)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param({}, IssueToken("Billing App"), Invalid(BAD_NAME), id="a name that is not valid gets no token"),
        pytest.param({}, IssueToken("doorman-extra"), Invalid(BAD_NAME), id="a reserved name gets no token"),
        pytest.param(dict(apps=[an_app()]), IssueToken("billing"), Taken(), id="a name already registered gets no token"),
        pytest.param(
            dict(apps=[another_app("BILLING")]),
            IssueToken("billing"),
            Taken("The name 'billing' is the title of the app 'reports': that app must change its title first."),
            id="a name that is another app's title gets no token, and the answer names that app",
        ),
    ],
)
def test_issue_token(given, when, then):
    assert controller(**given).issue_token(when) == then


def test_a_disabled_apps_title_holds_its_name_too():
    reports = another_app("Billing")
    disabled = App(reports.id, reports.definition, reports.client_uuid, reports.service_account_id, "store-2", "model-2", True)
    then = controller(apps=[disabled]).issue_token(IssueToken("billing"))
    assert then == Taken("The name 'billing' is the title of the app 'reports': that app must change its title first.")


def test_a_token_issued_before_a_title_took_its_name_still_finds_the_name_refused_and_stays_unused():
    apps = controller(apps=[another_app()], tokens=())
    issued = apps.issue_token(IssueToken("billing"))
    reports = another_app("Billing")
    assert apps.update(Update(reports.id, reports.definition)) == Updated()
    assert apps.register(Register(issued.token, a_definition())) == Invalid("The name 'billing' is another app's title.")
    assert apps.update(Update(reports.id, another_app("Monthly reports").definition)) == Updated()
    assert isinstance(apps.register(Register(issued.token, a_definition())), Registered)


def test_an_issued_token_registers_one_app_within_a_day():
    apps = controller(tokens=())
    issued = apps.issue_token(IssueToken("billing"))
    assert isinstance(issued, Issued) and issued.expires_at == LATER
    assert isinstance(apps.register(Register(issued.token, a_definition())), Registered)
    assert apps.register(Register(issued.token, a_definition())) == TokenInvalid()


def test_a_token_registers_only_its_name_and_is_not_used_up_by_another():
    apps = controller(tokens=())
    issued = apps.issue_token(IssueToken("billing"))
    assert apps.register(Register(issued.token, a_definition(name="reports"))) == TokenInvalid()
    assert isinstance(apps.register(Register(issued.token, a_definition())), Registered)


def test_every_token_is_different_and_long():
    apps = controller()
    first, second = apps.issue_token(IssueToken("billing")).token, apps.issue_token(IssueToken("billing")).token
    assert first != second and min(len(first), len(second)) >= 40


def test_a_token_issued_before_its_name_was_taken_finds_it_taken():
    apps = controller(tokens=())
    first, second = apps.issue_token(IssueToken("billing")), apps.issue_token(IssueToken("billing"))
    assert isinstance(apps.register(Register(first.token, a_definition())), Registered)
    assert apps.register(Register(second.token, a_definition())) == Taken()


def test_a_name_held_only_by_a_leftover_client_still_gets_a_token_and_registration_finds_it_taken():
    apps = controller(tokens=(), identity=FakeIdentity(taken={"billing"}))
    issued = apps.issue_token(IssueToken("billing"))
    assert isinstance(issued, Issued)
    assert apps.register(Register(issued.token, a_definition())) == Taken()


def test_a_name_registered_by_another_app_leaves_other_names_free():
    apps = controller(apps=[an_app()], tokens=())
    assert isinstance(apps.issue_token(IssueToken("reports")), Issued)


class UnwritableTokens(FakeTokenRepo):
    def add(self, digest, name, expires_at):
        raise RuntimeError("the database is down")


def test_a_token_that_cannot_be_stored_is_never_handed_out():
    with pytest.raises(RuntimeError):
        controller(token_repo=UnwritableTokens()).issue_token(IssueToken("billing"))
