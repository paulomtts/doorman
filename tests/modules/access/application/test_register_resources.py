"""Use case: an app registers several items of one type in one call, optionally granting one owner a role on each."""

import pytest

from app.modules.access.contract import (
    Conflicting,
    Done,
    GrantRole,
    PartlyDone,
    RegisterResource,
    RegisterResources,
    Rejected,
    Resource,
    Unreachable,
)
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeDirectory, FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import ChangesOnTake, FailsAfter, World, WritesLocked, controller, outcome
from tests.modules.access.builders import ANA, BO, a_catalog, a_grant, a_person

ONE, TWO = Resource("invoice", "1"), Resource("invoice", "2")
BOTH = RegisterResources("billing", "invoice", ("1", "2"))
OWNED = RegisterResources("billing", "invoice", ("1", "2"), ANA, "editor")
CUT_OFF = 1_000
TAKEN = "An item is already registered, roles are held on it, and the owner does not hold this one there."


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param({}, BOTH, Done(), id="every item is registered"),
        pytest.param(dict(people=[a_person()]), OWNED, Done(), id="and its owner granted the role on each"),
        pytest.param(
            {}, RegisterResources("billing", "contract", ("1",)), Rejected("The app has no such resource type or action."), id="a bad type"
        ),
        pytest.param(
            {},
            RegisterResources("billing", "invoice", ("1", "a/b")),
            Rejected("A resource ID is 1 to 128 letters, digits or _ - . @ | =."),
            id="one bad ID refuses the whole call",
        ),
        pytest.param(
            {},
            RegisterResources("billing", "invoice", tuple(str(n) for n in range(101))),
            Rejected("One call makes at most 100 changes."),
            id="too many",
        ),
        pytest.param(
            dict(people=[a_person(roles=())]), OWNED, Rejected("The person is not a member of the app."), id="an owner who is not a member"
        ),
        pytest.param(
            dict(people=[a_person()]),
            RegisterResources("billing", "invoice", ("1",), ANA, "member"),
            Rejected("The role 'member' permits nothing on 'invoice'."),
            id="an owner's role that permits nothing there",
        ),
        pytest.param(
            dict(catalogs=[a_catalog(cut_off=CUT_OFF)]),
            RegisterResources("billing", "invoice", ("1",), issued_at=CUT_OFF),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="a token from before the cut-off",
        ),
        pytest.param(dict(catalogs=[a_catalog(disabled=True)]), BOTH, Rejected("The app is disabled."), id="a disabled app"),
        pytest.param(dict(directory=FakeDirectory(down=True)), OWNED, Unreachable(), id="an identity system that is down"),
        pytest.param(
            dict(people=[a_person()], resources=[TWO], grants=[a_grant(TWO, BO)]),
            OWNED,
            Conflicting(TAKEN),
            id="an existing item someone else holds a role on refuses the whole call",
        ),
        pytest.param(
            dict(people=[a_person()], relations=FailsAfter(FakeRelations(), "write", 1)),
            OWNED,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ("1",)),
            id="a permission store that fails part-way",
        ),
    ],
)
def test_register_resources(given, when, then):
    assert controller(**given).register_resources(when) == then


def test_one_bad_entry_changes_nothing():
    world = World(people=[a_person()])
    before = world.state()
    world.access.register_resources(RegisterResources("billing", "invoice", ("1", "a/b"), ANA, "editor"))
    assert world.state() == before


@pytest.mark.parametrize(
    "ids, owner, role",
    [
        pytest.param(("1", "2"), None, None, id="items alone"),
        pytest.param(("1", "2", "1"), ANA, "editor", id="items with their owner, duplicates once"),
        pytest.param(("1",), BO, "editor", id="an owner who is not a member is refused"),
        pytest.param(("1",), ANA, "member", id="a role that permits nothing is refused"),
    ],
)
def test_a_call_with_lists_does_what_registering_and_granting_one_by_one_does(ids, owner, role):
    one, each = World(people=[a_person()]), World(people=[a_person()])
    together = one.access.register_resources(RegisterResources("billing", "invoice", ids, owner, role))
    apart = set()
    for id in ids:
        registered = each.access.register_resource(RegisterResource("billing", Resource("invoice", id)))
        granted = each.access.grant(GrantRole("billing", Resource("invoice", id), owner, role)) if owner else registered
        apart.add(granted)
        if granted != registered:
            each.records.remove_resource("billing", Resource("invoice", id))
    assert (one.state(), {together}) == (each.state(), apart)


def test_a_disable_while_waiting_lands_nothing():
    catalog = a_catalog()
    world = World(people=[a_person()], catalogs=[catalog], locks=ChangesOnTake(catalog, 1, lambda c: setattr(c, "disabled", True)))
    assert world.access.register_resources(OWNED) == Rejected("The app is disabled.")
    assert world.records.resources == set()


@pytest.mark.parametrize(
    "grants",
    [
        pytest.param([], id="an existing item nobody holds a role on, as an earlier call left it part-way"),
        pytest.param([a_grant(ONE)], id="an existing item the owner already holds the role on"),
        pytest.param([a_grant(ONE), a_grant(ONE, BO, "viewer")], id="and others hold roles on it too"),
    ],
)
def test_an_existing_item_goes_to_its_owner_only_when_that_takes_nothing_from_anyone(grants):
    world = World(people=[a_person()], resources=[ONE], grants=grants)
    assert world.access.register_resources(OWNED) == Done()
    assert world.relations.tuples == {*grants, a_grant(ONE), a_grant(TWO)}


@pytest.mark.parametrize(
    "grants",
    [
        pytest.param([a_grant(ONE, BO)], id="someone else holds the role"),
        pytest.param([a_grant(ONE, role="viewer")], id="the owner holds another role"),
    ],
)
def test_an_existing_item_held_otherwise_refuses_the_whole_call_and_changes_nothing(grants):
    world = World(people=[a_person()], resources=[ONE], grants=grants)
    before = world.state()
    assert world.access.register_resources(OWNED) == Conflicting(TAKEN)
    assert world.state() == before


def test_an_item_taken_between_the_checks_and_its_turn_stops_the_call_part_way():
    world = World(people=[a_person()])
    world.locks = TakesOnHold(world, 2, TWO)
    world.access = controller(directory=world.directory, records=world.records, relations=world.relations, locks=world.locks)
    result = world.access.register_resources(OWNED)
    assert result == PartlyDone(f"{TAKEN} {PART_WAY}", False, ("1",))
    assert world.relations.tuples == {a_grant(ONE), a_grant(TWO, BO)}


class TakesOnHold(FakeLocks):
    """On its `take`-th hold, someone else registers `resource` and is granted a role on it first."""

    def __init__(self, world, take, resource):
        super().__init__()
        self._world, self._take, self._resource = world, take, resource

    def hold(self, key):
        if len(self.taken) + 1 == self._take:
            self._world.records.add_resource("billing", self._resource)
            self._world.records.add_grant("billing", a_grant(self._resource, BO))
            self._world.relations.write(None, a_grant(self._resource, BO))
        return super().hold(key)


def test_each_item_takes_the_lock_alone_and_every_write_is_under_it():
    locks = FakeLocks()
    records, relations = FakeRecords(), FakeRelations()
    access = controller(
        directory=WritesLocked(FakeDirectory([a_person()]), locks),
        records=WritesLocked(records, locks),
        relations=WritesLocked(relations, locks),
        locks=locks,
    )
    assert access.register_resources(OWNED) == Done()
    assert locks.taken == ["billing", "billing"]
    assert (records.resources, relations.tuples) == ({("billing", ONE), ("billing", TWO)}, {a_grant(ONE), a_grant(TWO)})


def test_sent_again_after_a_failure_part_way_the_call_finishes():
    directory, records, relations = FakeDirectory([a_person()]), FakeRecords(), FakeRelations()
    first = controller(directory=directory, records=records, relations=FailsAfter(relations, "write", 1)).register_resources(OWNED)
    assert type(first) is PartlyDone
    assert controller(directory=directory, records=records, relations=relations).register_resources(OWNED) == Done()
    assert relations.tuples == {a_grant(ONE), a_grant(TWO)}


def test_another_apps_items_are_untouched():
    records = FakeRecords()
    access = controller(records=records, catalogs=[a_catalog(), a_catalog("reports")])
    access.register_resources(RegisterResources("reports", "invoice", ("1",)))
    assert records.resources == {("reports", ONE)}


@pytest.mark.parametrize(
    "records, then",
    [
        pytest.param(
            FailsAfter(FakeRecords(), "add_grant", 0, RuntimeError),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the database at the first item's grant, after the item was stored",
        ),
        pytest.param(
            FailsAfter(FakeRecords(), "grants_on", 2, RuntimeError),
            RuntimeError,
            id="the database reading the first item again, before any write",
        ),
    ],
)
def test_a_failure_in_the_first_item_says_some_changes_may_have_been_made_once_a_write_was_begun(records, then):
    assert outcome(lambda: controller(people=[a_person()], records=records).register_resources(OWNED)) == then


def test_an_unexpected_error_that_stops_a_call_part_way_is_still_logged_with_its_cause(caplog):
    records = FailsAfter(FakeRecords(), "add_grant", 0, RuntimeError)
    controller(people=[a_person()], records=records).register_resources(OWNED)
    assert [record.exc_info[0] for record in caplog.records if record.exc_info] == [RuntimeError]
