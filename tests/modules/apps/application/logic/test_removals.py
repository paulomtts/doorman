from app.modules.apps.application.logic.removals import removed_roles, still_in_use
from tests.modules.apps.builders import a_definition


def test_a_role_left_out_of_the_new_definition_is_removed():
    assert removed_roles(a_definition(), a_definition(roles={"viewer": ()})) == {"editor"}


def test_a_role_that_loses_every_permission_on_a_type_still_blocks_its_item_grants():
    new = a_definition(roles={"viewer": ()})
    assert still_in_use(new, [], [("invoice", "viewer")], []) == ("role 'viewer' is granted on 'invoice' items",)
