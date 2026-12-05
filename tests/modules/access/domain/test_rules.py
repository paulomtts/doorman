import pytest

from app.modules.access.domain.email import Email
from app.modules.access.domain.errors import InvalidEmail, InvalidResource, NotMember, UnknownPermission, UnknownRole
from app.modules.access.domain.published import Resource
from tests.modules.access.builders import a_catalog, a_grant, a_person


def test_an_address_is_lowercased():
    assert Email("Ana@Example.com").address == "ana@example.com"


@pytest.mark.parametrize(
    "address",
    [
        pytest.param("", id="empty"),
        pytest.param("ana", id="no domain"),
        pytest.param("a b@example.com", id="a space"),
        pytest.param("a" * 250 + "@example.com", id="too long"),
        pytest.param("a..b@example.com", id="two dots"),
        pytest.param('a"b@example.com', id="a quote"),
        pytest.param("o'brien@example.com", id="an apostrophe the identity system refuses in a sign-in name"),
        pytest.param("a\x00b@example.com", id="a control character"),
        pytest.param("a" * 65 + "@example.com", id="a long local part"),
        pytest.param("a@-example.com", id="a domain starting with a hyphen"),
    ],
)
def test_a_bad_address_is_refused(address):
    with pytest.raises(InvalidEmail):
        Email(address)


@pytest.mark.parametrize(
    "identifier",
    [
        pytest.param("", id="empty"),
        pytest.param("a:b", id="a colon"),
        pytest.param("a b", id="a space"),
        pytest.param("a" * 129, id="too long"),
    ],
)
def test_a_resource_id_that_could_confuse_the_store_is_refused(identifier):
    with pytest.raises(InvalidResource):
        Resource("invoice", identifier).check()


def test_a_catalog_refuses_what_the_app_never_declared():
    catalog = a_catalog()
    with pytest.raises(UnknownRole):
        catalog.require_roles(["member", "owner"])
    with pytest.raises(UnknownPermission):
        catalog.action_of("invoice:delete", "invoice")


def test_only_a_member_passes_the_membership_requirement():
    with pytest.raises(NotMember):
        a_person(roles=("editor",)).require_member()


def test_equal_grants_are_one_grant():
    assert len({a_grant(), a_grant()}) == 1


@pytest.mark.parametrize(
    "permission, roles",
    [
        pytest.param("invoice:view", {"viewer", "editor"}, id="every role that includes it"),
        pytest.param("invoice:edit", {"editor"}, id="only the roles that include it"),
        pytest.param("invoice:void", set(), id="none for an action no role includes"),
    ],
)
def test_the_roles_granting_a_permission(permission, roles):
    assert a_catalog().roles_granting(permission) == roles


def test_only_declared_roles_take_part_in_a_check():
    assert a_catalog().declared({"member", "editor", "made_by_hand"}) == {"member", "editor"}


@pytest.mark.parametrize(
    "enabled, activated, waits",
    [
        pytest.param(True, False, True, id="an unfinished account"),
        pytest.param(True, True, False, id="a finished account"),
        pytest.param(False, False, False, id="a disabled account"),
    ],
)
def test_who_awaits_a_setup_link(enabled, activated, waits):
    assert a_person(enabled=enabled, activated=activated).awaits_setup() is waits
