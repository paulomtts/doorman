"""Use case: an app invites a person."""

import pytest

from app.modules.access.contract import Invite, Invited, Rejected, Unreachable
from app.modules.access.domain.errors import AddressUnavailable
from tests.fakes.access import FakeDirectory
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, a_person


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param({}, Invite("billing", "new@example.com"), Invited("user-new@example.com"), id="an unknown address gets an account"),
        pytest.param(
            dict(people=[a_person()], emails={"ana@example.com": ANA}),
            Invite("billing", "Ana@Example.com", ("viewer",)),
            Invited(ANA),
            id="a known address keeps its account, whatever its case",
        ),
        pytest.param({}, Invite("billing", "not-an-address"), Rejected("The email address is not valid."), id="a bad address is rejected"),
        pytest.param(
            {},
            Invite("billing", "a@example.com", ("owner",)),
            Rejected("The app has no role: owner."),
            id="a role the app never declared is rejected",
        ),
        pytest.param({}, Invite("reports", "a@example.com"), Rejected("The app does not exist."), id="an unknown app is rejected"),
        pytest.param(
            dict(directory=FakeDirectory(down=True)),
            Invite("billing", "a@example.com"),
            Unreachable(),
            id="an identity system that is down is reported",
        ),
    ],
)
def test_invite(given, when, then):
    assert controller(**given).invite(when) == then


@pytest.mark.parametrize(
    "people, emails, emailed",
    [
        pytest.param([], {}, ["user-ana@example.com"], id="a new account is emailed"),
        pytest.param([a_person(activated=False, roles=())], {"ana@example.com": ANA}, [ANA], id="an unfinished account is emailed again"),
        pytest.param([a_person(roles=())], {"ana@example.com": ANA}, [], id="an active account is not emailed"),
        pytest.param(
            [a_person(enabled=False, activated=False, roles=())], {"ana@example.com": ANA}, [], id="a disabled account is not emailed"
        ),
    ],
)
def test_invite_emails_only_unfinished_accounts(people, emails, emailed):
    directory = FakeDirectory(people, emails)
    controller(directory=directory).invite(Invite("billing", "ana@example.com"))
    assert directory.emailed == emailed
    assert "member" in directory.people[directory.emails["ana@example.com"]].roles


def test_an_invitation_with_roles_also_makes_the_person_a_member():
    directory = FakeDirectory()
    controller(directory=directory).invite(Invite("billing", "ana@example.com", ("editor",)))
    assert directory.people[directory.emails["ana@example.com"]].roles == {"member", "editor"}


class SignInNameTaken(FakeDirectory):
    def create(self, email):
        raise AddressUnavailable()


def test_an_address_that_cannot_have_an_account_is_rejected_with_its_reason():
    answer = controller(directory=SignInNameTaken()).invite(Invite("billing", "a@example.com"))
    assert answer == Rejected("That address cannot be invited: an account already uses it as its sign-in name.")
