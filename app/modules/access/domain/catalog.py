from collections.abc import Iterable, Mapping

from app.kernel.logic.roles import MEMBER, permits_on
from app.modules.access.domain.errors import UnknownPermission, UnknownRole


class Catalog:
    """What one app declared, and where its permission data lives."""

    def __init__(
        self,
        app: str,
        client_uuid: str,
        store_id: str,
        model_id: str,
        home_url: str | None,
        resource_types: Mapping[str, tuple[str, ...]],
        roles: Mapping[str, tuple[str, ...]],
    ):
        self.app, self.client_uuid = app, client_uuid
        self.store_id, self.model_id = store_id, model_id
        self.home_url = home_url
        self.resource_types, self.roles = resource_types, roles

    def require_type(self, kind: str) -> None:
        if kind not in self.resource_types:
            raise UnknownPermission()

    def require_roles(self, roles: Iterable[str]) -> None:
        unknown = sorted(set(roles) - {MEMBER, *self.roles})
        if unknown:
            raise UnknownRole(f"The app has no role: {', '.join(unknown)}.")

    def require_item_role(self, role: str, kind: str) -> None:
        """A role can be granted on an item only when it permits something on that type."""
        self.require_type(kind)
        if not permits_on(self.roles.get(role, ()), kind):
            raise UnknownRole(f"The role '{role}' permits nothing on '{kind}'.")

    def declared(self, held: Iterable[str]) -> frozenset[str]:
        """Only roles the app declared take part in a check: one added by hand in the identity system means nothing."""
        return frozenset(held) & {MEMBER, *self.roles}

    def action_of(self, permission: str, kind: str) -> str:
        named, _, action = permission.partition(":")
        if named != kind or action not in self.resource_types.get(kind, ()):
            raise UnknownPermission()
        return action

    def is_granted_by_some_role(self, permission: str) -> bool:
        return any(permission in permissions for permissions in self.roles.values())
