from typing import Protocol

from app.modules.apps.domain.published import Definition


class PermissionModel(Protocol):
    """Where each app's types, roles and permissions are described for permission checks."""

    def create(self, definition: Definition) -> tuple[str, str]:
        """A new store and its model: (store ID, model ID)."""
        ...

    def replace(self, store_id: str, definition: Definition) -> str: ...
    def delete(self, store_id: str) -> None: ...
