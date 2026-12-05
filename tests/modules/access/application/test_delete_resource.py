"""Use case: an app deletes an item."""

import pytest

from app.modules.access.contract import DeleteResource, Done, Rejected, Resource, Unreachable
from tests.fakes.access import FakeRecords, FakeRelations
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import INVOICE, a_grant


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(dict(resources=[INVOICE]), DeleteResource("billing", INVOICE), Done(), id="a registered item is deleted"),
        pytest.param({}, DeleteResource("billing", INVOICE), Rejected("The resource is not registered."), id="an unknown item is rejected"),
        pytest.param(
            dict(resources=[INVOICE]),
            DeleteResource("billing", Resource("contract", "1")),
            Rejected("The app has no such resource type or action."),
            id="an undeclared type is rejected",
        ),
        pytest.param(
            dict(resources=[INVOICE], grants=[a_grant()], relations=FakeRelations(down=True)),
            DeleteResource("billing", INVOICE),
            Unreachable(),
            id="a permission store that is down is reported",
        ),
    ],
)
def test_delete_resource(given, when, then):
    assert controller(**given).delete_resource(when) == then


def test_deleting_an_item_removes_its_grants():
    records, relations = FakeRecords([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    controller(records=records, relations=relations).delete_resource(DeleteResource("billing", INVOICE))
    assert (records.resources, records.grants, relations.tuples) == (set(), set(), set())


def test_a_deletion_that_cannot_remove_grants_keeps_the_item_and_the_record():
    records = FakeRecords([INVOICE], [a_grant()])
    controller(records=records, relations=FakeRelations([a_grant()], down=True)).delete_resource(DeleteResource("billing", INVOICE))
    assert (records.resources, records.grants) == ({("billing", INVOICE)}, {("billing", a_grant())})


class RecordsDown(FakeRecords):
    """Postgres fails once the first record is to be removed."""

    def remove_grant(self, app, grant):
        raise RuntimeError("the database is down")


def test_a_deletion_postgres_fails_part_way_keeps_the_item_and_its_records():
    records, relations = RecordsDown([INVOICE], [a_grant()]), FakeRelations([a_grant()])
    with pytest.raises(RuntimeError):
        controller(records=records, relations=relations).delete_resource(DeleteResource("billing", INVOICE))
    assert (relations.tuples, records.grants, records.resources) == (set(), {("billing", a_grant())}, {("billing", INVOICE)})
