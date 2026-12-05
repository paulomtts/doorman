from collections.abc import Iterable
from typing import Protocol

from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.person import Person
from app.modules.access.domain.published import Member
from app.modules.access.domain.values import UserId


class Directory(Protocol):
    """The accounts shared by all apps, and which of each app's roles they hold."""

    def find(self, email: str) -> UserId | None: ...
    def create(self, email: str) -> UserId: ...
    def available(self, email: str) -> bool:
        """Whether `find` or `create` would give this address an account: no other account uses it as its sign-in
        name while having another address."""
        ...

    def person(self, catalog: Catalog, user: UserId, *, fresh: bool = True) -> Person | None:
        """With `fresh=False` the answer may be up to 30 seconds old."""
        ...

    def add_roles(self, catalog: Catalog, user: UserId, roles: Iterable[str]) -> None: ...
    def remove_roles(self, catalog: Catalog, user: UserId, roles: Iterable[str]) -> None: ...
    def send_setup(self, catalog: Catalog, user: UserId) -> None:
        """Emails the link to set a password and verify the address."""
        ...

    def members(self, catalog: Catalog) -> tuple[Member, ...]:
        """Everyone holding at least one of the roles the app declared, `member` included, with those roles."""
        ...
