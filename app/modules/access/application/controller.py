import logging
from collections.abc import Callable

from app.kernel.errors import DomainError, Unavailable
from app.modules.access.application.services.grants_service import GrantsService
from app.modules.access.application.services.membership_service import MembershipService
from app.modules.access.contract import (
    AddRoles,
    AddRolesEachResult,
    AddRolesResult,
    Allowed,
    AllowedListed,
    Check,
    CheckEach,
    CheckEachResult,
    CheckedEach,
    CheckResult,
    Conflicting,
    DeleteResource,
    DeleteResourceResult,
    DeleteResources,
    DeleteResourcesResult,
    Denied,
    Done,
    GrantResult,
    GrantRole,
    GrantRoles,
    GrantRolesResult,
    GrantsListed,
    Invite,
    Invited,
    InvitedEach,
    InviteEach,
    InviteEachResult,
    InviteResult,
    Limited,
    ListAllowed,
    ListAllowedResult,
    ListGrants,
    ListGrantsResult,
    ListMembers,
    ListMembersResult,
    MembersListed,
    PartlyDone,
    RegisterResource,
    RegisterResourceResult,
    RegisterResources,
    RegisterResourcesResult,
    Rejected,
    RemoveMembers,
    RemoveMembersResult,
    RemoveRoles,
    RemoveRolesEachResult,
    RemoveRolesResult,
    RevokeResult,
    RevokeRole,
    RevokeRoles,
    RevokeRolesResult,
    Unreachable,
)
from app.modules.access.domain.errors import Interrupted, ItemTaken, Rejection, TooManyInvitations
from app.modules.access.domain.page import Page

logger = logging.getLogger(__name__)


class AccessController:
    def __init__(self, membership: MembershipService, grants: GrantsService):
        self._membership, self._grants = membership, grants

    def invite(self, command: Invite) -> InviteResult:
        try:
            user = self._membership.invite(command.app, command.email, command.roles, command.issued_at)
        except TooManyInvitations as limited:
            return Limited(limited.retry_after)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Invited(user)

    def invite_each(self, command: InviteEach) -> InviteEachResult:
        try:
            users = self._membership.invite_each(command.app, command.emails, command.roles, command.issued_at)
        except Interrupted as stopped:
            return _partly(stopped)
        except TooManyInvitations as limited:
            return Limited(limited.retry_after)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return InvitedEach(users)

    def remove_members(self, command: RemoveMembers) -> RemoveMembersResult:
        """Only the app is checked before the first removal, and every failure of a dependency comes after it."""
        try:
            self._membership.remove_each(command.app, command.users, command.issued_at)
        except Interrupted as stopped:
            return _partly(stopped)
        except Rejection as error:
            return Rejected(error.reason)
        return Done()

    def register_resources(self, command: RegisterResources) -> RegisterResourcesResult:
        c = command
        try:
            return _each(lambda: self._grants.register_each(c.app, c.kind, c.ids, c.owner, c.role, c.issued_at))
        except ItemTaken as error:
            return Conflicting(error.reason)

    def delete_resources(self, command: DeleteResources) -> DeleteResourcesResult:
        return _each(lambda: self._grants.delete_each(command.app, command.kind, command.ids, command.issued_at))

    def grant_roles(self, command: GrantRoles) -> GrantRolesResult:
        c = command
        return _each(lambda: self._grants.grant_each(c.app, c.resource, c.users, c.roles, c.issued_at))

    def revoke_roles(self, command: RevokeRoles) -> RevokeRolesResult:
        c = command
        return _each(lambda: self._grants.revoke_each(c.app, c.resource, c.users, c.roles, c.issued_at))

    def add_roles(self, command: AddRoles) -> AddRolesResult:
        try:
            self._membership.add_roles(command.app, command.user, command.roles, command.issued_at)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def add_roles_each(self, command: AddRoles) -> AddRolesEachResult:
        """The list form: a failure of the one write to the identity system says that some changes may have been
        made, since a dependency that failed may have acted first."""
        try:
            self._membership.add_roles(command.app, command.user, command.roles, command.issued_at, [])
        except Interrupted as stopped:
            return _partly(stopped)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def remove_roles(self, command: RemoveRoles) -> RemoveRolesResult:
        try:
            self._membership.remove_roles(command.app, command.user, command.roles, command.issued_at)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def remove_roles_each(self, command: RemoveRoles) -> RemoveRolesEachResult:
        """The list form: a failure once a write began says that some changes may have been made: with `member` among
        the roles, once the person's grants began to go; without it, on the one write to the identity system."""
        try:
            self._membership.remove_roles(command.app, command.user, command.roles, command.issued_at, [])
        except Interrupted as stopped:
            return _partly(stopped)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def register_resource(self, command: RegisterResource) -> RegisterResourceResult:
        try:
            self._grants.register(command.app, command.resource, command.issued_at)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def delete_resource(self, command: DeleteResource) -> DeleteResourceResult:
        try:
            self._grants.delete_resource(command.app, command.resource, command.issued_at)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def grant(self, command: GrantRole) -> GrantResult:
        try:
            self._grants.grant(command.app, command.resource, command.user, command.role, command.issued_at)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return Done()

    def revoke(self, command: RevokeRole) -> RevokeResult:
        try:
            self._grants.revoke(command.app, command.resource, command.user, command.role, command.issued_at)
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

    def check_each(self, command: CheckEach) -> CheckEachResult:
        try:
            answers = self._grants.allows_each(command.app, command.user, command.permissions, command.resource)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return CheckedEach(answers)

    def list_allowed(self, command: ListAllowed) -> ListAllowedResult:
        page = Page(command.resource_type, command.after, command.limit)
        try:
            ids, following = self._grants.allowed(command.app, command.user, command.permission, page)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return AllowedListed(ids, following)

    def list_members(self, command: ListMembers) -> ListMembersResult:
        try:
            members = self._membership.members(command.app)
        except Rejection as error:
            return Rejected(error.reason)
        except Unavailable:
            return Unreachable()
        return MembersListed(members)

    def list_grants(self, command: ListGrants) -> ListGrantsResult:
        try:
            grants = self._grants.listed(command.app)
        except Rejection as error:
            return Rejected(error.reason)
        return GrantsListed(grants)


def _each(change: Callable[[], None]) -> Done | Rejected | Unreachable | PartlyDone:
    """An `ItemTaken`, which only registering raises, is left to its caller to answer."""
    try:
        change()
    except Interrupted as stopped:
        return _partly(stopped)
    except ItemTaken:
        raise
    except Rejection as error:
        return Rejected(error.reason)
    except Unavailable:
        return Unreachable()
    return Done()


def _partly(stopped: Interrupted) -> PartlyDone:
    """An error doorman did not expect, such as Postgres failing, is answered as a dependency's failure; it is logged
    with its traceback, as the server logs one that answers 500."""
    cause = stopped.__cause__
    if cause is not None and not isinstance(cause, DomainError):
        logger.error("A call with lists stopped part-way on an unexpected error.", exc_info=cause)
    return PartlyDone(stopped.reason, isinstance(stopped.cause, Unavailable), stopped.done)
