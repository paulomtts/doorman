from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from app.modules.apps.domain.published import Definition


@dataclass(frozen=True)
class Credentials:
    client_uuid: str
    service_account_id: str
    secret: str


class Identity(Protocol):
    """The system that signs people and apps in, holding one client per app."""

    def create(self, definition: Definition) -> Credentials: ...
    def update(self, client_uuid: str, definition: Definition) -> None: ...
    def delete(self, client_uuid: str) -> None: ...
    def set_enabled(self, client_uuid: str, enabled: bool) -> None: ...
    def renew_secret(self, client_uuid: str) -> str: ...
    def held_roles(self, client_uuid: str, roles: Iterable[str]) -> frozenset[str]:
        """Which of these roles at least one person holds."""
        ...

    def add_callback_scope(self, name: str) -> None:
        """Lets doorman ask for a token whose only audience is the app `name`, to call it back with."""
        ...

    def remove_callback_scope(self, name: str) -> None:
        """Undoes `add_callback_scope`; a scope that is not there is nothing to do."""
        ...
