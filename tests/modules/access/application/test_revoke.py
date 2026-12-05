"""Use case: an app takes a role on one item away."""

import pytest

from app.modules.access.contract import Done, Rejected, Resource, RevokeRole, Unreachable
from tests.fakes.access import FakeRecords, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, INVOICE, a_grant

EDITOR = RevokeRole("billing", INVOICE, ANA, "editor")


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(resources=[INVOICE], grants=[a_grant()]), EDITOR, Done(), id="a grant is revoked"),
        pytest.param(dict(resources=[INVOICE]), EDITOR, Done(), id="revoking what was never granted is harmless"),
        pytest.param({}, EDITOR, Rejected("The resource is not registered."), id="an unknown item is rejected"),
        pytest.param(
            dict(resources=[INVOICE]),
            RevokeRole("billing", Resource("contract", "1"), ANA, "editor"),
            Rejected("The app has no such resource type or action."),
            id="an undeclared type is rejected",
        ),
        pytest.param(
            dict(resources=[INVOICE]),
            RevokeRole("billing", INVOICE, ANA, "member"),
            Rejected("The role 'member' permits nothing on 'invoice'."),
            id="a role that permits nothing there is rejected",
        ),
        pytest.param(
            dict(resources=[INVOICE], relations=FakeRelations(down=True)),
            EDITOR,
            Unreachable(),
            id="a permission store that is down is reported",
        ),
    ],
)
def test_revoke(given, when, then):
    assert controller(**given).revoke(when) == then


def test_revoking_removes_the_record_and_the_effect():
    records, relations = FakeRecords([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    controller(records=records, relations=relations).revoke(EDITOR)
    assert (records.grants, relations.tuples) == (set(), set())


def test_a_revocation_that_fails_stays_on_record():
    records = FakeRecords([INVOICE], [a_grant()])
    controller(records=records, relations=FakeRelations([a_grant()], down=True)).revoke(EDITOR)
    assert records.grants == {("billing", a_grant())}


class RecordsDown(FakeRecords):
    """Postgres fails once the first record is to be removed."""

    def remove_grant(self, app, grant):
        raise RuntimeError("the database is down")


def test_a_revocation_postgres_fails_after_the_store_keeps_the_record_without_effect():
    records, relations = RecordsDown([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    with pytest.raises(RuntimeError):
        controller(records=records, relations=relations).revoke(EDITOR)
    assert (relations.tuples, records.grants) == (set(), {("billing", a_grant())})
