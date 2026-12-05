"""Use case: an app deletes several items of one type in one call."""

from contextlib import suppress

import pytest

from app.modules.access.contract import DeleteResource, DeleteResources, Done, PartlyDone, Rejected, Resource, Unreachable
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import World, WritesLocked, controller
from tests.modules.access.builders import BO, a_catalog, a_grant

ONE, TWO, THREE = Resource("invoice", "1"), Resource("invoice", "2"), Resource("invoice", "3")
GRANTS = [a_grant(ONE), a_grant(TWO, BO, "viewer"), a_grant(THREE)]
GIVEN = dict(resources=[ONE, TWO, THREE], grants=GRANTS)
BOTH = DeleteResources("billing", "invoice", ("1", "2"))
CUT_OFF = 1_000


class RecordsThatFailToRemove(FakeRecords):
    def remove_resources(self, app, resources):
        raise RuntimeError("the connection dropped")


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(GIVEN, BOTH, Done(), id="every item is deleted"),
        pytest.param(
            GIVEN,
            DeleteResources("billing", "invoice", ("1", "9")),
            Rejected("The resource is not registered."),
            id="one unknown item refuses the whole call",
        ),
        pytest.param(
            GIVEN, DeleteResources("billing", "contract", ("1",)), Rejected("The app has no such resource type or action."), id="a bad type"
        ),
        pytest.param(
            GIVEN,
            DeleteResources("billing", "invoice", tuple(str(n) for n in range(101))),
            Rejected("One call makes at most 100 changes."),
            id="too many",
        ),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(cut_off=CUT_OFF)]),
            DeleteResources("billing", "invoice", ("1",), issued_at=CUT_OFF),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="a token from before the cut-off",
        ),
        pytest.param(dict(**GIVEN, locks=FakeLocks(busy=True)), BOTH, Unreachable(), id="the app's lock cannot be had"),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(disabled=True)]),
            DeleteResources("billing", "invoice", ()),
            Rejected("The app is disabled."),
            id="an empty list for a disabled app",
        ),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(cut_off=CUT_OFF)]),
            DeleteResources("billing", "invoice", (), issued_at=CUT_OFF),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="an empty list with a token from before the cut-off",
        ),
        pytest.param(
            dict(**GIVEN, relations=FakeRelations(down=True)),
            BOTH,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="a permission store that is down may have acted",
        ),
    ],
)
def test_delete_resources(given, when, then):
    assert controller(**given).delete_resources(when) == then


def test_one_bad_entry_changes_nothing():
    world = World(**GIVEN)
    before = world.state()
    world.access.delete_resources(DeleteResources("billing", "invoice", ("1", "9")))
    assert world.state() == before


@pytest.mark.parametrize(
    "ids",
    [
        pytest.param(("1", "2"), id="items with their grants"),
        pytest.param(("1", "1"), id="duplicates count once"),
        pytest.param(("9",), id="an unknown item is refused"),
    ],
)
def test_a_call_with_lists_does_what_the_single_deletions_do(ids):
    one, each = World(**GIVEN), World(**GIVEN)
    together = one.access.delete_resources(DeleteResources("billing", "invoice", ids))
    apart = {each.access.delete_resource(DeleteResource("billing", Resource("invoice", id))) for id in dict.fromkeys(ids)}
    assert (one.state(), {together}) == (each.state(), apart)


@pytest.mark.parametrize(
    "records, relations",
    [
        pytest.param(FakeRecords, FakeRelations(GRANTS, down=True), id="the permission store"),
        pytest.param(RecordsThatFailToRemove, FakeRelations(GRANTS), id="the database, after the store acted"),
    ],
)
def test_a_failure_leaves_every_item_registered_and_every_grant_on_record_so_the_call_can_be_sent_again(records, relations):
    records = records([ONE, TWO, THREE], GRANTS)
    stopped = controller(records=records, relations=relations).delete_resources(BOTH)
    assert stopped == PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ())
    assert records.resources == {("billing", item) for item in (ONE, TWO, THREE)}
    assert records.grants == {("billing", grant) for grant in GRANTS}
    healthy = FakeRecords([ONE, TWO, THREE], GRANTS)
    assert controller(records=healthy, relations=FakeRelations(GRANTS)).delete_resources(BOTH) == Done()
    assert (healthy.resources, healthy.grants) == ({("billing", THREE)}, {("billing", a_grant(THREE))})


class RecordsThatFailOnceToRemove(FakeRecords):
    def remove_resources(self, app, resources):
        if TWO in resources and not getattr(self, "failed", False):
            self.failed = True
            raise RuntimeError("the connection dropped")
        super().remove_resources(app, resources)


class RelationsThatFailAfterOne(FakeRelations):
    def delete(self, catalog, grants):
        super().delete(catalog, grants[:1])
        if a_grant(TWO, BO, "viewer") in grants and not getattr(self, "failed", False):
            self.failed = True
            raise RuntimeError("the connection dropped")
        super().delete(catalog, grants)


@pytest.mark.parametrize(
    "records, relations",
    [
        pytest.param(RecordsThatFailOnceToRemove([ONE, TWO, THREE], GRANTS), FakeRelations(GRANTS), id="the database"),
        pytest.param(FakeRecords([ONE, TWO, THREE], GRANTS), RelationsThatFailAfterOne(GRANTS), id="the permission store, part-way"),
    ],
)
def test_a_list_delete_that_failed_part_way_succeeds_when_sent_again(records, relations):
    access = controller(records=records, relations=relations)
    with suppress(RuntimeError):
        access.delete_resources(BOTH)
    assert ("billing", TWO) in records.resources
    assert access.delete_resources(BOTH) == Done()
    assert (records.resources, records.grants, relations.tuples) == ({("billing", THREE)}, {("billing", a_grant(THREE))}, {a_grant(THREE)})


def test_the_whole_list_is_deleted_under_one_hold_of_the_lock_and_every_write_is_under_it():
    locks = FakeLocks()
    records, relations = FakeRecords([ONE, TWO, THREE], GRANTS), FakeRelations(GRANTS)
    access = controller(records=WritesLocked(records, locks), relations=WritesLocked(relations, locks), locks=locks)
    assert access.delete_resources(BOTH) == Done()
    assert locks.taken == ["billing"]
    assert relations.tuples == {a_grant(THREE)}


def test_another_apps_items_are_untouched():
    records = FakeRecords([ONE], [a_grant(ONE)])
    records.add_resource("reports", ONE)
    access = controller(records=records, catalogs=[a_catalog(), a_catalog("reports")])
    assert access.delete_resources(DeleteResources("reports", "invoice", ("1",))) == Done()
    assert (records.resources, records.grants) == ({("billing", ONE)}, {("billing", a_grant(ONE))})


def test_an_empty_list_changes_nothing_and_takes_no_lock():
    world = World(**GIVEN, locks=FakeLocks(busy=True))
    before = world.state()
    assert world.access.delete_resources(DeleteResources("billing", "invoice", ())) == Done()
    assert (world.state(), world.locks.taken) == (before, [])
