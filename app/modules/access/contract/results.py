from dataclasses import dataclass

from app.modules.access.domain.values import UserId


@dataclass(frozen=True)
class Invited:
    user: UserId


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
class Rejected:
    reason: str


@dataclass(frozen=True)
class Unreachable:
    pass


InviteResult = Invited | Rejected | Unreachable
AddRolesResult = Done | Rejected | Unreachable
RemoveRolesResult = Done | Rejected | Unreachable
RegisterResourceResult = Done | Rejected | Unreachable
DeleteResourceResult = Done | Rejected | Unreachable
GrantResult = Done | Rejected | Unreachable
RevokeResult = Done | Rejected | Unreachable
CheckResult = Allowed | Denied | Rejected | Unreachable
