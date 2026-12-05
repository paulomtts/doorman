from collections.abc import Iterable, Mapping

from app.kernel.logic.cut_off import issued_after_cut_off
from app.kernel.logic.roles import MEMBER, permits_on
from app.modules.access.domain.errors import TokenCutOff, UnknownPermission, UnknownRole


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
        disabled: bool = False,
        cut_off: int | None = None,
    ):
        self.app, self.client_uuid = app, client_uuid
        self.store_id, self.model_id = store_id, model_id
        self.home_url = home_url
        self.resource_types, self.roles = resource_types, roles
        self.disabled, self.cut_off = disabled, cut_off

    def require_current(self, issued_at: int) -> None:
        """A change is made only on a token issued after the app's last cut-off (epoch seconds)."""
        if not issued_after_cut_off(issued_at, self.cut_off):
            raise TokenCutOff()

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
        return bool(self.roles_granting(permission))

    def roles_granting(self, permission: str) -> frozenset[str]:
        """The declared roles that include the permission: the only ones, app-wide or on an item, through which a check
        can allow it."""
        return frozenset(role for role, permissions in self.roles.items() if permission in permissions)
