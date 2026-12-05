"""Use case: an app removes several people in one call."""

import pytest

from app.modules.access.contract import Done, PartlyDone, Rejected, RemoveMembers, RemoveRoles, UserId
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import ChangesOnTake, FailsAfter, World, WritesLocked, controller, outcome
from tests.modules.access.builders import ANA, BO, INVOICE, a_catalog, a_grant, a_person

STRANGER = UserId("00000000-0000-0000-0000-00000000000c")
GRANTS = [a_grant(), a_grant(user=BO, role="viewer")]
GIVEN = dict(people=[a_person(roles=("member", "editor")), a_person(BO)], resources=[INVOICE], grants=GRANTS)
BOTH = RemoveMembers("billing", (ANA, BO))
CUT_OFF = 1_000
CUT_OFF_REASON = "The caller's token was issued before the app's last cut-off: fetch a new token."


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(GIVEN, BOTH, Done(), id="every person is removed"),
        pytest.param(GIVEN, RemoveMembers("billing", (ANA, STRANGER)), Done(), id="a stranger has nothing to remove"),
        pytest.param(
            GIVEN,
            RemoveMembers("billing", tuple(UserId(f"00000000-0000-0000-0000-{n:012x}") for n in range(101))),
            Rejected("One call makes at most 100 changes."),
            id="too many",
        ),
        pytest.param(dict(**GIVEN, catalogs=[a_catalog(disabled=True)]), BOTH, Rejected("The app is disabled."), id="a disabled app"),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(cut_off=CUT_OFF)]),
            RemoveMembers("billing", (ANA, BO), issued_at=CUT_OFF),
            Rejected(CUT_OFF_REASON),
            id="a token from before the cut-off",
        ),
        pytest.param(
            dict(GIVEN, relations=FailsAfter(FakeRelations(GRANTS), "delete", 1)),
            BOTH,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, (ANA,)),
            id="a permission store that fails part-way",
        ),
    ],
)
def test_remove_members(given, when, then):
    assert controller(**given).remove_members(when) == then


@pytest.mark.parametrize(
    "users",
    [
        pytest.param((ANA, BO), id="members with roles and grants"),
        pytest.param((ANA, ANA, STRANGER), id="duplicates once, and a stranger"),
    ],
)
def test_a_call_with_a_list_does_what_the_single_removals_do(users):
    one, each = World(**GIVEN), World(**GIVEN)
    together = one.access.remove_members(RemoveMembers("billing", users))
    apart = {each.access.remove_roles(RemoveRoles("billing", user, ("member",))) for user in users}
    assert (one.state(), {together}) == (each.state(), apart)
    assert {grant.user for _, grant in one.records.grants}.isdisjoint(users)


def test_a_disable_that_lands_part_way_stops_the_rest_and_says_some_were_made():
    catalog = a_catalog()
    world = World(**GIVEN, catalogs=[catalog], locks=ChangesOnTake(catalog, 2, lambda c: setattr(c, "disabled", True)))
    assert world.access.remove_members(BOTH) == PartlyDone(f"The app is disabled. {PART_WAY}", False, (ANA,))
    assert (world.directory.people[ANA].roles, world.directory.people[BO].roles) == (frozenset(), {"member"})


def test_each_person_takes_the_lock_alone_and_every_write_is_under_it():
    locks = FakeLocks()
    directory, records, relations = FakeDirectory(GIVEN["people"]), FakeRecords([INVOICE], GRANTS), FakeRelations(GRANTS)
    access = controller(
        directory=WritesLocked(directory, locks),
        records=WritesLocked(records, locks),
        relations=WritesLocked(relations, locks),
        locks=locks,
    )
    assert access.remove_members(BOTH) == Done()
    assert locks.taken == ["billing", "billing"]


def test_sent_again_after_a_failure_part_way_the_call_finishes():
    directory, records, relations = FakeDirectory(GIVEN["people"]), FakeRecords([INVOICE], GRANTS), FakeRelations(GRANTS)
    assert (
        type(controller(directory=directory, records=records, relations=FailsAfter(relations, "delete", 1)).remove_members(BOTH))
        is PartlyDone
    )
    assert controller(directory=directory, records=records, relations=relations).remove_members(BOTH) == Done()
    assert (directory.people[ANA].roles, directory.people[BO].roles, records.grants, relations.tuples) == (
        frozenset(),
        frozenset(),
        set(),
        set(),
    )


def test_another_apps_grants_are_untouched():
    records = FakeRecords([INVOICE], GRANTS)
    records.add_grant("reports", a_grant())
    controller(people=GIVEN["people"], records=records, catalogs=[a_catalog(), a_catalog("reports")]).remove_members(
        RemoveMembers("reports", (ANA,))
    )
    assert records.grants == {("billing", grant) for grant in GRANTS}


@pytest.mark.parametrize(
    "records, then",
    [
        pytest.param(
            FailsAfter(FakeRecords([INVOICE], GRANTS), "remove_grant", 0, RuntimeError),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the database at the first person's first record, after the store acted",
        ),
        pytest.param(
            FailsAfter(FakeRecords([INVOICE], GRANTS), "grants_of", 0, RuntimeError),
            RuntimeError,
            id="the database reading the first person's grants, before any write",
        ),
    ],
)
def test_a_failure_in_the_first_removal_says_some_changes_may_have_been_made_once_a_write_was_begun(records, then):
    access = controller(people=GIVEN["people"], records=records, relations=FakeRelations(GRANTS))
    assert outcome(lambda: access.remove_members(BOTH)) == then
