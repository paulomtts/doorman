"""Use case: an app invites several addresses in one call."""

import pytest

from app.modules.access.contract import Invite, InvitedEach, InviteEach, Limited, PartlyDone, Rejected, Unreachable
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeDirectory, FakeQuotas, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import ChangesOnTake, FailsAfter, World, WritesLocked, controller, outcome
from tests.modules.access.builders import ANA, INVOICE, a_catalog, a_grant, a_person

NEW, KNOWN = "new@example.com", "ana@example.com"
BOTH = InviteEach("billing", (NEW, KNOWN), ("viewer",))
GIVEN = dict(people=[a_person()], emails={KNOWN: ANA})
CUT_OFF = 1_000


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(GIVEN, BOTH, InvitedEach(((NEW, "user-new@example.com"), (KNOWN, ANA))), id="every address is invited"),
        pytest.param(
            GIVEN,
            InviteEach("billing", ("Ana@Example.com", KNOWN, KNOWN)),
            InvitedEach((("Ana@Example.com", ANA), (KNOWN, ANA))),
            id="spellings of one address are invited once and each answered",
        ),
        pytest.param(
            GIVEN, InviteEach("billing", (NEW, "not-an-address")), Rejected("The email address is not valid."), id="one bad address"
        ),
        pytest.param(GIVEN, InviteEach("billing", (NEW,), ("owner",)), Rejected("The app has no role: owner."), id="an undeclared role"),
        pytest.param(
            dict(**GIVEN, directory=FakeDirectory(unavailable=["taken@example.com"])),
            InviteEach("billing", (NEW, "taken@example.com")),
            Rejected("That address cannot be invited: an account already uses it as its sign-in name."),
            id="an address another account holds as its sign-in name refuses the whole call",
        ),
        pytest.param(
            {},
            InviteEach("billing", tuple(f"a{n}@example.com" for n in range(101))),
            Rejected("One call makes at most 100 changes."),
            id="too many",
        ),
        pytest.param(dict(catalogs=[a_catalog(disabled=True)]), BOTH, Rejected("The app is disabled."), id="a disabled app"),
        pytest.param(
            dict(catalogs=[a_catalog(cut_off=CUT_OFF)]),
            InviteEach("billing", (NEW,), issued_at=CUT_OFF),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="a token from before the cut-off",
        ),
        pytest.param(dict(directory=FakeDirectory(down=True)), BOTH, Unreachable(), id="an identity system that is down"),
        pytest.param(
            dict(directory=FailsAfter(FakeDirectory(), "send_setup", 1)),
            InviteEach("billing", (NEW, "bo@example.com")),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, (NEW,)),
            id="mail that fails part-way",
        ),
        pytest.param(dict(**GIVEN, quotas=FakeQuotas(refused=["inbox-day:"], takes=2)), BOTH, Limited(60), id="a limit that is reached"),
    ],
)
def test_invite_each(given, when, then):
    assert controller(**given).invite_each(when) == then


def test_one_bad_entry_changes_nothing():
    world = World(**GIVEN)
    before = world.state()
    world.access.invite_each(InviteEach("billing", (NEW, KNOWN, "not-an-address")))
    assert world.state() == before


@pytest.mark.parametrize(
    "emails, roles",
    [
        pytest.param((NEW, KNOWN), ("viewer",), id="a new address and a member"),
        pytest.param((KNOWN, "ANA@example.com"), (), id="one address twice"),
        pytest.param((NEW,), ("owner",), id="an undeclared role is refused"),
    ],
)
def test_a_call_with_a_list_does_what_the_single_invitations_do(emails, roles):
    one, each = World(**GIVEN), World(**GIVEN)
    together = one.access.invite_each(InviteEach("billing", emails, roles))
    apart = [each.access.invite(Invite("billing", email, roles)) for email in emails]
    assert one.state() == each.state()
    if isinstance(together, InvitedEach):
        assert dict(together.users) == {email: result.user for email, result in zip(emails, apart, strict=True)}
    else:
        assert {together} == set(apart)


def test_a_disable_that_lands_part_way_stops_the_rest_and_says_some_were_made():
    catalog = a_catalog()
    world = World(**GIVEN, catalogs=[catalog], locks=ChangesOnTake(catalog, 2, lambda c: setattr(c, "disabled", True)))
    assert world.access.invite_each(BOTH) == PartlyDone(f"The app is disabled. {PART_WAY}", False, (NEW,))


def test_each_address_takes_the_lock_alone_and_every_write_is_under_it():
    locks = FakeLocks()
    directory = FakeDirectory(GIVEN["people"], GIVEN["emails"])
    access = controller(directory=WritesLocked(directory, locks), locks=locks)
    assert type(access.invite_each(BOTH)) is InvitedEach
    assert locks.taken == ["billing", "billing"]
    assert directory.people["user-new@example.com"].roles == {"member", "viewer"}


def test_sent_again_after_a_failure_part_way_the_call_finishes():
    directory = FakeDirectory()
    emails = InviteEach("billing", (NEW, "bo@example.com"), ("viewer",))
    assert type(controller(directory=FailsAfter(directory, "send_setup", 1)).invite_each(emails)) is PartlyDone
    assert type(controller(directory=directory).invite_each(emails)) is InvitedEach
    assert {user: person.roles for user, person in directory.people.items()} == {
        "user-new@example.com": {"member", "viewer"},
        "user-bo@example.com": {"member", "viewer"},
    }


def test_inviting_someone_who_left_drops_their_grants_in_that_app_only():
    records = FakeRecords([INVOICE], [a_grant()])
    records.add_grant("reports", a_grant())
    directory = FakeDirectory([a_person(roles=())], {KNOWN: ANA})
    controller(directory=directory, records=records, relations=FakeRelations(), catalogs=[a_catalog(), a_catalog("reports")]).invite_each(
        InviteEach("reports", (KNOWN, NEW))
    )
    assert records.grants == {("billing", a_grant())}


SPELLINGS = ("ana@example.com", "Ana@Example.com", "bo+news@example.com")


def test_every_limit_is_counted_for_each_address_spellings_once():
    quotas = FakeQuotas()
    controller(**GIVEN, quotas=quotas).invite_each(InviteEach("billing", SPELLINGS))
    assert sorted(key.split(":")[0] for key, _, _ in quotas.counted) == ["invite", "invite"]
    assert quotas.kept() == sorted(key for key, _, _ in quotas.taken)
    assert sorted(key.split(":")[0] for key, _, _ in quotas.taken) == ["inbox-day", "inbox-day", "invite-day", "invite-day"]


def test_a_limit_that_refuses_one_address_refuses_the_call_gives_back_every_daily_count_and_sends_nothing():
    quotas, directory = FakeQuotas(refused=["inbox-day:"], takes=2), FakeDirectory()
    result = controller(directory=directory, quotas=quotas).invite_each(InviteEach("billing", (NEW, "bo@example.com")))
    assert (result, quotas.kept(), directory.emailed) == (Limited(60), [], [])


def test_a_call_refused_by_its_checks_counts_nothing():
    quotas = FakeQuotas()
    controller(quotas=quotas).invite_each(InviteEach("billing", (NEW, "not-an-address")))
    assert (quotas.counted, quotas.taken) == ([], [])


def test_a_call_that_stops_part_way_keeps_the_counts_of_the_addresses_it_invited():
    quotas = FakeQuotas()
    access = controller(directory=FailsAfter(FakeDirectory(), "send_setup", 1), quotas=quotas)
    result = access.invite_each(InviteEach("billing", (NEW, "bo@example.com")))
    assert type(result) is PartlyDone
    first = next(key for key, _, _ in quotas.taken if key.startswith("inbox-day:"))
    assert quotas.kept() == sorted([first, "invite-day:billing"])


class Broken(FakeDirectory):
    def find(self, email):
        raise RuntimeError("boom")


def test_a_call_that_fails_unexpectedly_gives_back_every_daily_count():
    quotas = FakeQuotas()
    with pytest.raises(RuntimeError):
        controller(directory=Broken(), quotas=quotas).invite_each(BOTH)
    assert quotas.kept() == []


LEFT = dict(people=[a_person(roles=())], emails={KNOWN: ANA}, relations=FakeRelations([a_grant()]))


@pytest.mark.parametrize(
    "given, then",
    [
        pytest.param(
            dict(LEFT, records=FailsAfter(FakeRecords([INVOICE], [a_grant()]), "remove_grant", 0, RuntimeError)),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the database dropping the grants of someone who left, after the store acted",
        ),
        pytest.param(
            dict(directory=FailsAfter(FakeDirectory(), "person", 0, RuntimeError)),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="an unexpected error once a new account was made",
        ),
        pytest.param(
            dict(LEFT, records=FailsAfter(FakeRecords([INVOICE], [a_grant()]), "grants_of", 0, RuntimeError)),
            RuntimeError,
            id="the database reading the grants of someone who left, before any write",
        ),
    ],
)
def test_a_failure_in_the_first_address_says_some_changes_may_have_been_made_once_a_write_was_begun(given, then):
    assert outcome(lambda: controller(**given).invite_each(InviteEach("billing", (KNOWN, NEW)))) == then
