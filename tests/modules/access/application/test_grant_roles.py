"""Use case: an app grants several people several roles on one item, in one call."""

import pytest

from app.modules.access.contract import Done, GrantRole, GrantRoles, PartlyDone, Rejected, Resource, Unreachable, UserId
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import ChangesOnTake, FailsAfter, World, WritesLocked, controller, outcome
from tests.modules.access.builders import ANA, BO, INVOICE, a_catalog, a_grant, a_person

GIVEN = dict(people=[a_person(), a_person(BO)], resources=[INVOICE])
BOTH = GrantRoles("billing", INVOICE, (ANA, BO), ("editor", "viewer"))
CUT_OFF = 1_000
MANY = tuple(UserId(f"00000000-0000-0000-0000-{n:012x}") for n in range(51))


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(GIVEN, BOTH, Done(), id="members are granted every role"),
        pytest.param(
            dict(people=[a_person(), a_person(BO, roles=())], resources=[INVOICE]),
            BOTH,
            Rejected("The person is not a member of the app."),
            id="one non-member refuses the whole call",
        ),
        pytest.param(
            GIVEN,
            GrantRoles("billing", INVOICE, (ANA, BO), ("editor", "member")),
            Rejected("The role 'member' permits nothing on 'invoice'."),
            id="one role that permits nothing there refuses the whole call",
        ),
        pytest.param(dict(people=GIVEN["people"]), BOTH, Rejected("The resource is not registered."), id="an unknown item"),
        pytest.param(
            GIVEN,
            GrantRoles("billing", INVOICE, MANY, ("editor", "viewer")),
            Rejected("One call makes at most 100 changes."),
            id="too many",
        ),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(cut_off=CUT_OFF)]),
            GrantRoles("billing", INVOICE, (ANA, BO), ("editor",), issued_at=CUT_OFF),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="a token from before the cut-off",
        ),
        pytest.param(dict(**GIVEN, catalogs=[a_catalog(disabled=True)]), BOTH, Rejected("The app is disabled."), id="a disabled app"),
        pytest.param(dict(resources=[INVOICE], directory=FakeDirectory(down=True)), BOTH, Unreachable(), id="an identity system down"),
        pytest.param(
            dict(**GIVEN, relations=FailsAfter(FakeRelations(), "write", 2)),
            BOTH,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, (ANA,)),
            id="a permission store that fails part-way",
        ),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(disabled=True)]),
            GrantRoles("billing", INVOICE, (ANA,), ()),
            Rejected("The app is disabled."),
            id="an empty list for a disabled app",
        ),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(cut_off=1_000)]),
            GrantRoles("billing", INVOICE, (ANA,), (), issued_at=1_000),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="an empty list with a token from before the cut-off",
        ),
    ],
)
def test_grant_roles(given, when, then):
    assert controller(**given).grant_roles(when) == then


def test_one_bad_entry_changes_nothing():
    world = World(people=[a_person(), a_person(BO, roles=())], resources=[INVOICE])
    before = world.state()
    world.access.grant_roles(BOTH)
    assert world.state() == before


@pytest.mark.parametrize(
    "people, users, roles",
    [
        pytest.param([a_person(), a_person(BO)], (ANA, BO), ("editor", "viewer"), id="every member is granted every role"),
        pytest.param([a_person(), a_person(BO)], (ANA, ANA, BO), ("editor", "editor"), id="duplicates count once"),
        pytest.param([a_person()], (ANA,), ("editor",), id="one person, one role"),
        pytest.param([a_person(), a_person(BO, roles=())], (BO,), ("editor",), id="a non-member is refused"),
        pytest.param([a_person()], (ANA,), ("member",), id="a role that permits nothing is refused"),
    ],
)
def test_a_call_with_lists_does_what_the_single_grants_do(people, users, roles):
    one, each = World(people=people, resources=[INVOICE]), World(people=people, resources=[INVOICE])
    together = one.access.grant_roles(GrantRoles("billing", INVOICE, users, roles))
    apart = {each.access.grant(GrantRole("billing", INVOICE, user, role)) for user in users for role in roles}
    assert (one.state(), {together}) == (each.state(), apart)


@pytest.mark.parametrize(
    "change, reason",
    [
        pytest.param(lambda catalog: setattr(catalog, "disabled", True), "The app is disabled.", id="the app disabled"),
        pytest.param(
            lambda catalog: setattr(catalog, "cut_off", CUT_OFF),
            "The caller's token was issued before the app's last cut-off: fetch a new token.",
            id="a cut-off",
        ),
    ],
)
def test_each_person_is_checked_again_under_the_lock_and_a_refusal_part_way_says_some_were_made(change, reason):
    catalog = a_catalog()
    world = World(**GIVEN, catalogs=[catalog], locks=ChangesOnTake(catalog, 2, change))
    result = world.access.grant_roles(GrantRoles("billing", INVOICE, (ANA, BO), ("editor",), issued_at=CUT_OFF))
    assert result == PartlyDone(f"{reason} {PART_WAY}", False, (ANA,))
    assert world.records.grants == {("billing", a_grant())}


class RemovesOnTake(FakeLocks):
    """On its `take`-th hold, `user` loses the role `member` first, as if removed while the call waited."""

    def __init__(self, directory, take, user):
        super().__init__()
        self._directory, self._take, self._user = directory, take, user

    def hold(self, key):
        if len(self.taken) + 1 == self._take:
            self._directory.people[self._user].roles -= {"member"}
        return super().hold(key)


def test_each_persons_membership_is_read_again_under_the_lock():
    world = World(**GIVEN)
    locks = RemovesOnTake(world.directory, 2, BO)
    access = controller(directory=world.directory, records=world.records, relations=world.relations, locks=locks)
    result = access.grant_roles(GrantRoles("billing", INVOICE, (ANA, BO), ("editor",)))
    assert result == PartlyDone(f"The person is not a member of the app. {PART_WAY}", False, (ANA,))
    assert world.relations.tuples == {a_grant()}


def test_each_person_takes_the_lock_alone_and_every_write_is_under_it():
    locks = FakeLocks()
    records, relations = FakeRecords([INVOICE]), FakeRelations()
    access = controller(
        directory=WritesLocked(FakeDirectory([a_person(), a_person(BO)]), locks),
        records=WritesLocked(records, locks),
        relations=WritesLocked(relations, locks),
        locks=locks,
    )
    assert access.grant_roles(BOTH) == Done()
    assert locks.taken == ["billing", "billing"]
    assert len(relations.tuples) == 4


def test_sent_again_after_a_failure_part_way_the_call_finishes():
    records, relations = FakeRecords([INVOICE]), FakeRelations()
    directory = FakeDirectory([a_person(), a_person(BO)])
    first = controller(directory=directory, records=records, relations=FailsAfter(relations, "write", 3)).grant_roles(BOTH)
    assert type(first) is PartlyDone
    assert controller(directory=directory, records=records, relations=relations).grant_roles(BOTH) == Done()
    assert relations.tuples == {a_grant(user=user, role=role) for user in (ANA, BO) for role in ("editor", "viewer")}
    assert records.grants == {("billing", grant) for grant in relations.tuples}


def test_empty_lists_change_nothing_and_take_no_lock():
    locks = FakeLocks()
    access = controller(people=[a_person()], resources=[INVOICE], locks=locks)
    assert access.grant_roles(GrantRoles("billing", INVOICE, (), ("editor",))) == Done()
    assert access.grant_roles(GrantRoles("billing", INVOICE, (ANA,), ())) == Done()
    assert locks.taken == []


def test_another_apps_grants_are_untouched():
    other = Resource("invoice", "123")
    records = FakeRecords([INVOICE])
    records.add_resource("reports", other)
    records.add_grant("reports", a_grant(user=BO))
    access = controller(people=GIVEN["people"], records=records, catalogs=[a_catalog(), a_catalog("reports")])
    assert access.grant_roles(GrantRoles("reports", INVOICE, (ANA,), ("viewer",))) == Done()
    assert {grant for app, grant in records.grants if app == "billing"} == set()
    assert {grant for app, grant in records.grants if app == "reports"} == {a_grant(user=BO), a_grant(role="viewer")}


@pytest.mark.parametrize(
    "records, then",
    [
        pytest.param(
            FailsAfter(FakeRecords([INVOICE]), "add_grant", 1, RuntimeError),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the database at the first person's second role",
        ),
        pytest.param(
            FailsAfter(FakeRecords([INVOICE]), "has_resource", 1, RuntimeError),
            RuntimeError,
            id="the database reading the item again for the first person, before any write",
        ),
    ],
)
def test_a_failure_in_the_first_person_says_some_changes_may_have_been_made_once_a_write_was_begun(records, then):
    assert outcome(lambda: controller(people=GIVEN["people"], records=records).grant_roles(BOTH)) == then
