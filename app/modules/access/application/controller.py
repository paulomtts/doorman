from app.kernel.errors import Unavailable
from app.modules.access.application.services.grants_service import GrantsService
from app.modules.access.application.services.membership_service import MembershipService
from app.modules.access.contract import (
    AddRoles,
    AddRolesResult,
    Allowed,
    Check,
    CheckResult,
    DeleteResource,
    DeleteResourceResult,
    Denied,
    Done,
    GrantResult,
    GrantRole,
    Invite,
    Invited,
    InviteResult,
    RegisterResource,
    RegisterResourceResult,
    Rejected,
    RemoveRoles,
    RemoveRolesResult,
    RevokeResult,
    RevokeRole,
    Unreachable,
)
from app.modules.access.domain.errors import Rejection


class AccessController:
    def __init__(self, membership: MembershipService, grants: GrantsService):
        self._membership, self._grants = membership, grants

    def invite(self, command: Invite) -> InviteResult:
        try:
            user = self._membership.invite(command.app, command.email, command.roles)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Invited(user)

    def add_roles(self, command: AddRoles) -> AddRolesResult:
        try:
            self._membership.add_roles(command.app, command.user, command.roles)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def remove_roles(self, command: RemoveRoles) -> RemoveRolesResult:
        try:
            self._membership.remove_roles(command.app, command.user, command.roles)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def register_resource(self, command: RegisterResource) -> RegisterResourceResult:
        try:
            self._grants.register(command.app, command.resource)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def delete_resource(self, command: DeleteResource) -> DeleteResourceResult:
        try:
            self._grants.delete_resource(command.app, command.resource)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def grant(self, command: GrantRole) -> GrantResult:
        try:
            self._grants.grant(command.app, command.resource, command.user, command.role)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def revoke(self, command: RevokeRole) -> RevokeResult:
        try:
            self._grants.revoke(command.app, command.resource, command.user, command.role)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def check(self, command: Check) -> CheckResult:
        try:
            allowed = self._grants.allows(command.app, command.user, command.permission, command.resource)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Allowed() if allowed else Denied()
