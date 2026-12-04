from typing import Protocol

from app.modules.apps.domain.values import AppId


class Usage(Protocol):
    def resource_types(self, app: AppId) -> frozenset[str]: ...
    def granted(self, app: AppId) -> frozenset[tuple[str, str]]:
        """The (resource type, role) pairs that have at least one grant."""
        ...
