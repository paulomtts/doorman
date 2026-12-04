"""Use case: an operator issues a registration token."""

from app.modules.apps.contract import Issued, IssueToken, Register, Registered, TokenInvalid
from tests.modules.apps.application.helpers import controller
from tests.modules.apps.builders import LATER, a_definition


def test_an_issued_token_registers_one_app_within_a_day():
    apps = controller(tokens=())
    issued = apps.issue_token(IssueToken())
    assert isinstance(issued, Issued) and issued.expires_at == LATER
    assert isinstance(apps.register(Register(issued.token, a_definition())), Registered)
    assert apps.register(Register(issued.token, a_definition(name="reports"))) == TokenInvalid()


def test_every_token_is_different_and_long():
    apps = controller()
    first, second = apps.issue_token(IssueToken()).token, apps.issue_token(IssueToken()).token
    assert first != second and min(len(first), len(second)) >= 40
