"""Use case: an app lists everyone who holds one of its roles."""

import pytest

from app.modules.access.contract import ListMembers, Member, MembersListed, Rejected, Unreachable, UserId
from tests.fakes.access import FakeDirectory
from tests.modules.access.application.helpers import controller
from tests.modules.access.builders import ANA, a_catalog, a_person

BO = UserId("00000000-0000-0000-0000-00000000000b")
PEOPLE = [a_person(roles=("member", "editor")), a_person(id=BO, roles=("viewer",)), a_person(id=UserId("c"), roles=())]
EMAILS = {"ana@example.com": ANA, "bo@example.com": BO}


@pytest.mark.parametrize(
    "given, when, then",
    [
        pytest.param(
            dict(people=PEOPLE, emails=EMAILS),
            ListMembers("billing"),
            MembersListed(
                (
                    Member(ANA, "ana@example.com", ("editor", "member")),
                    Member(BO, "bo@example.com", ("viewer",)),
                )
            ),
            id="everyone holding a role is listed, members or not",
        ),
        pytest.param(
            dict(people=[a_person(id=BO, roles=("member",)), a_person(roles=("member",))], emails=EMAILS),
            ListMembers("billing"),
            MembersListed((Member(ANA, "ana@example.com", ("member",)), Member(BO, "bo@example.com", ("member",)))),
            id="members are listed by address, whatever order the identity system answers in",
        ),
        pytest.param(
            dict(people=[a_person(roles=("member", "auditor")), a_person(id=BO, roles=("auditor",))], emails=EMAILS),
            ListMembers("billing"),
            MembersListed((Member(ANA, "ana@example.com", ("member",)),)),
            id="a role the app did not declare is not listed, nor is someone who holds only that",
        ),
        pytest.param({}, ListMembers("reports"), Rejected("The app does not exist."), id="an unknown app is rejected"),
        pytest.param(
            dict(catalogs=[a_catalog(disabled=True)]),
            ListMembers("billing"),
            Rejected("The app is disabled."),
            id="a disabled app is rejected",
        ),
        pytest.param(dict(directory=FakeDirectory(down=True)), ListMembers("billing"), Unreachable(), id="an identity system that is down"),
    ],
)
def test_list_members(given, when, then):
    assert controller(**given).list_members(when) == then
