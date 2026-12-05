"""Use case: an app invites a person."""

import pytest

from app.kernel.errors import Unavailable
from app.modules.access.contract import Invite, Invited, Limited, Rejected, Unreachable
from app.modules.access.domain.errors import AddressUnavailable
from tests.fakes.access import FakeDirectory, FakeQuotas, FakeRecords, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, INVOICE, a_grant, a_person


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
        pytest.param(
            dict(emails={"ana@example.com": ANA}),
            Invite("billing", "ana@example.com"),
            Rejected("The person is not a member of the app."),
            id="an account gone between being found and being read is rejected",
        ),
        pytest.param(
            dict(quotas=FakeQuotas(refused=["invite-day:"])), Invite("billing", "a@example.com"), Limited(60), id="a limit that is reached"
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


@pytest.mark.parametrize(
    "roles, kept",
    [
        pytest.param((), set(), id="someone who is not a member loses grants left from before"),
        pytest.param(("member",), {("billing", a_grant())}, id="a member keeps their grants"),
    ],
)
def test_an_invitation_starts_a_newcomer_without_leftover_grants(roles, kept):
    records, relations = FakeRecords([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    apps = controller(people=[a_person(roles=roles)], emails={"ana@example.com": ANA}, records=records, relations=relations)
    assert apps.invite(Invite("billing", "ana@example.com")) == Invited(ANA)
    assert (records.grants, relations.tuples) == (kept, {grant for _, grant in kept})


class UnsendableMail(FakeDirectory):
    def send_setup(self, catalog, user):
        raise Unavailable()


def test_an_invitation_of_a_member_whose_mail_fails_takes_back_only_the_roles_it_added():
    directory = UnsendableMail([a_person(activated=False, roles=("member", "viewer"))], {"ana@example.com": ANA})
    answer = controller(directory=directory).invite(Invite("billing", "ana@example.com", ("viewer", "editor")))
    assert (answer, directory.people[ANA].roles) == (Unreachable(), {"member", "viewer"})


def test_a_failed_invitation_of_someone_who_was_not_a_member_leaves_them_no_role():
    directory = UnsendableMail([a_person(activated=False, roles=("editor",))], {"ana@example.com": ANA})
    answer = controller(directory=directory).invite(Invite("billing", "ana@example.com", ("viewer",)))
    assert (answer, directory.people[ANA].roles) == (Unreachable(), set())


@pytest.mark.parametrize(
    "held, invited, after",
    [
        pytest.param(("editor",), (), {"member"}, id="a role left without membership is taken away"),
        pytest.param(("editor", "viewer", "by-hand"), ("viewer",), {"member", "viewer"}, id="only the roles the invitation names are left"),
        pytest.param(("member", "editor"), (), {"member", "editor"}, id="a member keeps the roles they hold"),
    ],
)
def test_someone_who_was_not_a_member_holds_only_what_the_invitation_gives(held, invited, after):
    directory = FakeDirectory([a_person(roles=held)], {"ana@example.com": ANA})
    assert controller(directory=directory).invite(Invite("billing", "ana@example.com", invited)) == Invited(ANA)
    assert directory.people[ANA].roles == after


class DownAfterCreating(FakeDirectory):
    def person(self, catalog, user, *, fresh=True):
        raise Unavailable()


def test_an_identity_system_that_fails_after_making_the_account_leaves_it_without_roles_or_mail():
    directory = DownAfterCreating()
    assert controller(directory=directory).invite(Invite("billing", "new@example.com")) == Unreachable()
    assert (directory.people["user-new@example.com"].roles, directory.emailed) == (frozenset(), [])


def test_an_invitation_that_cannot_delete_leftover_grants_changes_no_role():
    directory, records = FakeDirectory([a_person(roles=("editor",))], {"ana@example.com": ANA}), FakeRecords([INVOICE], [a_grant()])
    apps = controller(directory=directory, records=records, relations=FakeRelations([a_grant()], down=True))
    assert apps.invite(Invite("billing", "ana@example.com")) == Unreachable()
    assert (directory.people[ANA].roles, records.grants) == ({"editor"}, {("billing", a_grant())})


class RolesNotAdded(FakeDirectory):
    def add_roles(self, catalog, user, roles):
        raise Unavailable()


def test_an_invitation_whose_roles_cannot_be_added_leaves_someone_who_was_not_a_member_with_no_role():
    directory = RolesNotAdded([a_person(roles=("editor",))], {"ana@example.com": ANA})
    assert controller(directory=directory).invite(Invite("billing", "ana@example.com")) == Unreachable()
    assert (directory.people[ANA].roles, directory.emailed) == (set(), [])


class NothingTakenBack(UnsendableMail):
    def remove_roles(self, catalog, user, roles):
        raise Unavailable()


def test_an_invitation_whose_mail_and_take_back_both_fail_leaves_a_member_without_mail():
    directory = NothingTakenBack([a_person(activated=False, roles=("member",))], {"ana@example.com": ANA})
    assert controller(directory=directory).invite(Invite("billing", "ana@example.com", ("viewer",))) == Unreachable()
    assert (directory.people[ANA].roles, directory.emailed) == ({"member", "viewer"}, [])


DAY = 24 * 60 * 60


class FailsWith(FakeDirectory):
    def __init__(self, error):
        super().__init__()
        self._error = error

    def find(self, email):
        raise self._error


def test_each_invitation_limit_is_counted_over_its_own_window_per_app_and_inbox():
    quotas = FakeQuotas()
    controller(quotas=quotas).invite(Invite("billing", "Ana+news@Example.com"))
    inbox = quotas.counted[0][0].removeprefix("invite:billing:")
    assert quotas.counted == [(f"invite:billing:{inbox}", 3, 60)]
    assert quotas.taken == [(f"inbox-day:billing:{inbox}", 10, DAY), ("invite-day:billing", 200, DAY)]
    controller(quotas=quotas).invite(Invite("billing", "ana@example.com"))
    assert quotas.counted[1][0] == f"invite:billing:{inbox}"


@pytest.mark.parametrize(
    "given",
    [
        pytest.param(dict(emails={"ana@example.com": ANA}), id="a refused invitation"),
        pytest.param(dict(directory=FakeDirectory(down=True)), id="an identity system that is down"),
        pytest.param(dict(directory=FailsWith(RuntimeError("boom"))), id="a failure nobody expected"),
    ],
)
def test_a_failed_invitation_gives_back_its_daily_counts_but_not_the_minutes(given):
    quotas = FakeQuotas()
    try:
        controller(quotas=quotas, **given).invite(Invite("billing", "ana@example.com"))
    except RuntimeError:
        pass
    assert (quotas.kept(), len(quotas.counted)) == ([], 1)
    assert {window for _, window in quotas.given_back} == {FakeQuotas.WINDOW}


def test_an_invitation_that_succeeds_keeps_its_counts():
    quotas = FakeQuotas()
    controller(quotas=quotas).invite(Invite("billing", "ana@example.com"))
    assert [key.split(":")[0] for key in quotas.kept()] == ["inbox-day", "invite-day"]


def test_a_daily_limit_that_refuses_gives_back_the_one_counted_before_it_and_invites_nobody():
    quotas, directory = FakeQuotas(refused=["invite-day:"]), FakeDirectory()
    assert controller(quotas=quotas, directory=directory).invite(Invite("billing", "ana@example.com")) == Limited(60)
    assert (quotas.kept(), directory.emailed) == ([], [])


def test_a_bad_address_is_refused_before_anything_is_counted():
    quotas = FakeQuotas()
    controller(quotas=quotas).invite(Invite("billing", "not-an-address"))
    assert (quotas.counted, quotas.taken) == ([], [])
