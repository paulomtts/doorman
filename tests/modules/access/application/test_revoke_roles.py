"""Use case: an app takes several roles from several people on one item, in one call."""

import pytest

from app.modules.access.contract import Done, PartlyDone, Rejected, Resource, RevokeRole, RevokeRoles, Unreachable
from app.modules.access.domain.errors import PART_WAY
from tests.fakes.access import FakeRecords, FakeRelations
from tests.fakes.locks import FakeLocks
from tests.modules.access.application.helpers import FailsAfter, World, WritesLocked, controller, outcome
from tests.modules.access.builders import ANA, BO, INVOICE, a_catalog, a_grant, a_person

GRANTS = [a_grant(user=user, role=role) for user in (ANA, BO) for role in ("editor", "viewer")]
GIVEN = dict(people=[a_person(), a_person(BO)], resources=[INVOICE], grants=GRANTS)
BOTH = RevokeRoles("billing", INVOICE, (ANA, BO), ("editor", "viewer"))
CUT_OFF = 1_000


class RecordsFailingAfter(FakeRecords):
    """Postgres answers `times` removals of a grant, then fails."""

    def __init__(self, times, *args):
        super().__init__(*args)
        self.left = times

    def remove_grant(self, app, grant):
        if self.left == 0:
            raise RuntimeError("the connection dropped")
        self.left -= 1
        super().remove_grant(app, grant)


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(GIVEN, BOTH, Done(), id="every role is taken from every person"),
        pytest.param(dict(GIVEN, people=[]), BOTH, Done(), id="people need not be members, and a grant never made is fine"),
        pytest.param(
            GIVEN,
            RevokeRoles("billing", INVOICE, (ANA, BO), ("editor", "member")),
            Rejected("The role 'member' permits nothing on 'invoice'."),
            id="one role that permits nothing there refuses the whole call",
        ),
        pytest.param(dict(GIVEN, resources=[]), BOTH, Rejected("The resource is not registered."), id="an unknown item"),
        pytest.param(
            dict(**GIVEN, catalogs=[a_catalog(cut_off=CUT_OFF)]),
            RevokeRoles("billing", INVOICE, (ANA,), ("editor",), issued_at=CUT_OFF),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="a token from before the cut-off",
        ),
        pytest.param(dict(**GIVEN, locks=FakeLocks(busy=True)), BOTH, Unreachable(), id="the app's lock cannot be had"),
        pytest.param(
            dict(**GIVEN, relations=FakeRelations(down=True)),
            BOTH,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="a permission store that is down may have acted",
        ),
        pytest.param(
            dict(people=GIVEN["people"], records=RecordsFailingAfter(1, [INVOICE], GRANTS)),
            BOTH,
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, (ANA,)),
            id="the database failing part-way",
        ),
        pytest.param(
            dict(resources=[INVOICE], catalogs=[a_catalog(disabled=True)]),
            RevokeRoles("billing", INVOICE, (ANA,), ()),
            Rejected("The app is disabled."),
            id="an empty list for a disabled app",
        ),
        pytest.param(
            dict(resources=[INVOICE], catalogs=[a_catalog(cut_off=1_000)]),
            RevokeRoles("billing", INVOICE, (ANA,), (), issued_at=1_000),
            Rejected("The caller's token was issued before the app's last cut-off: fetch a new token."),
            id="an empty list with a token from before the cut-off",
        ),
    ],
)
def test_revoke_roles(given, when, then):
    assert controller(**given).revoke_roles(when) == then


def test_a_permission_store_that_is_down_leaves_every_grant_on_record():
    records = FakeRecords([INVOICE], GRANTS)
    controller(records=records, relations=FakeRelations(GRANTS, down=True)).revoke_roles(BOTH)
    assert records.grants == {("billing", grant) for grant in GRANTS}


@pytest.mark.parametrize(
    "users, roles",
    [
        pytest.param((ANA, BO), ("editor", "viewer"), id="every role from every person"),
        pytest.param((ANA, ANA), ("viewer", "viewer"), id="duplicates count once"),
        pytest.param((ANA,), ("member",), id="a role that permits nothing is refused"),
    ],
)
def test_a_call_with_lists_does_what_the_single_revocations_do(users, roles):
    one, each = World(**GIVEN), World(**GIVEN)
    together = one.access.revoke_roles(RevokeRoles("billing", INVOICE, users, roles))
    apart = {each.access.revoke(RevokeRole("billing", INVOICE, user, role)) for user in users for role in roles}
    assert (one.state(), {together}) == (each.state(), apart)


def test_one_hold_of_the_lock_covers_every_write():
    locks = FakeLocks()
    access = controller(
        records=WritesLocked(FakeRecords([INVOICE], GRANTS), locks), relations=WritesLocked(FakeRelations(GRANTS), locks), locks=locks
    )
    assert access.revoke_roles(BOTH) == Done()
    assert locks.taken == ["billing"]


def test_sent_again_after_a_failure_part_way_the_call_finishes():
    records, relations = RecordsFailingAfter(1, [INVOICE], GRANTS), FakeRelations(GRANTS)
    assert type(controller(records=records, relations=relations).revoke_roles(BOTH)) is PartlyDone
    records.left = 10
    assert controller(records=records, relations=relations).revoke_roles(BOTH) == Done()
    assert (records.grants, relations.tuples) == (set(), set())


def test_another_apps_grants_are_untouched():
    records = FakeRecords([INVOICE], GRANTS)
    records.add_resource("reports", INVOICE)
    access = controller(records=records, catalogs=[a_catalog(), a_catalog("reports")])
    assert access.revoke_roles(RevokeRoles("reports", Resource("invoice", "123"), (ANA, BO), ("editor", "viewer"))) == Done()
    assert records.grants == {("billing", grant) for grant in GRANTS}


@pytest.mark.parametrize(
    "records, then",
    [
        pytest.param(
            RecordsFailingAfter(0, [INVOICE], GRANTS),
            PartlyDone(f"A dependency is unavailable. {PART_WAY}", True, ()),
            id="the database at the first record, after the store acted",
        ),
        pytest.param(
            FailsAfter(FakeRecords([INVOICE], GRANTS), "has_resource", 0, RuntimeError),
            RuntimeError,
            id="the database reading the item, before any write",
        ),
    ],
)
def test_a_failure_before_any_record_is_removed_says_some_changes_may_have_been_made_once_a_write_was_begun(records, then):
    assert outcome(lambda: controller(people=GIVEN["people"], records=records).revoke_roles(BOTH)) == then


def test_empty_lists_change_nothing_and_take_no_lock():
    world = World(**GIVEN, locks=FakeLocks(busy=True))
    before = world.state()
    assert world.access.revoke_roles(RevokeRoles("billing", INVOICE, (), ("editor",))) == Done()
    assert world.access.revoke_roles(RevokeRoles("billing", INVOICE, (ANA,), ())) == Done()
    assert (world.state(), world.locks.taken) == (before, [])
