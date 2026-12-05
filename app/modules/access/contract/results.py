from dataclasses import dataclass

from app.modules.access.contract.views import GrantView
from app.modules.access.domain.published import Member
from app.modules.access.domain.values import UserId


@dataclass(frozen=True)
class Invited:
    user: UserId


@dataclass(frozen=True)
class InvitedEach:
    users: tuple[tuple[str, UserId], ...]
    """Each address, as given and once, with its user ID."""


@dataclass(frozen=True)
class Done:
    pass


@dataclass(frozen=True)
class Allowed:
    pass


@dataclass(frozen=True)
class Denied:
    pass


@dataclass(frozen=True)
class CheckedEach:
    answers: tuple[tuple[str, bool], ...]
    """Each permission asked, once and in the order asked, with whether it is allowed."""


@dataclass(frozen=True)
class AllowedListed:
    resource_ids: tuple[str, ...]
    next: str | None = None
    """Where the next page starts, to be sent back as `after`; None on the last page. A page may hold fewer items than
    asked for, even none, and still have a next."""


@dataclass(frozen=True)
class MembersListed:
    members: tuple[Member, ...]


@dataclass(frozen=True)
class GrantsListed:
    grants: tuple[GrantView, ...]


@dataclass(frozen=True)
class Rejected:
    reason: str


@dataclass(frozen=True)
class Limited:
    """A limit on invitations is reached; nothing was sent."""

    retry_after: int
    """Seconds until the limit's window ends."""


@dataclass(frozen=True)
class Conflicting:
    """The call would take something from someone, so nothing was changed."""

    reason: str


@dataclass(frozen=True)
class Unreachable:
    pass


@dataclass(frozen=True)
class PartlyDone:
    """A call with lists stopped after it had begun to change things: some changes may have been made, and sending
    the same call again is safe. `reason` says so."""

    reason: str
    unreachable: bool
    """Whether a dependency failed, rather than a refusal that came part-way."""
    done: tuple[str, ...] = ()
    """The entries, as given, whose change was made."""


InviteResult = Invited | Rejected | Limited | Unreachable
AddRolesResult = Done | Rejected | Unreachable
RemoveRolesResult = Done | Rejected | Unreachable
RegisterResourceResult = Done | Rejected | Unreachable
DeleteResourceResult = Done | Rejected | Unreachable
GrantResult = Done | Rejected | Unreachable
RevokeResult = Done | Rejected | Unreachable
InviteEachResult = InvitedEach | Rejected | Limited | Unreachable | PartlyDone
RemoveMembersResult = Done | Rejected | PartlyDone
AddRolesEachResult = Done | Rejected | Unreachable | PartlyDone
RemoveRolesEachResult = Done | Rejected | Unreachable | PartlyDone
RegisterResourcesResult = Done | Rejected | Conflicting | Unreachable | PartlyDone
DeleteResourcesResult = Done | Rejected | Unreachable | PartlyDone
GrantRolesResult = Done | Rejected | Unreachable | PartlyDone
RevokeRolesResult = Done | Rejected | Unreachable | PartlyDone
CheckResult = Allowed | Denied | Rejected | Unreachable
CheckEachResult = CheckedEach | Rejected | Unreachable
ListAllowedResult = AllowedListed | Rejected | Unreachable
ListMembersResult = MembersListed | Rejected | Unreachable
ListGrantsResult = GrantsListed | Rejected
