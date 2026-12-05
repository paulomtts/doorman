import re
from dataclasses import dataclass

from app.modules.access.domain.errors import InvalidResource
from app.modules.access.domain.values import MOST_PERMISSIONS, UserId

MOST_CHANGES = 100
"""The most changes one call with lists makes: ids, people times roles, roles, addresses or people."""
__all__ = ["MOST_CHANGES", "MOST_PERMISSIONS", "Member", "Resource"]
RESOURCE_ID = re.compile(r"[A-Za-z0-9_.@|=-]{1,128}")


@dataclass(frozen=True)
class Resource:
    """One item an app protects, such as invoice 123."""

    type: str
    id: str

    def check(self) -> None:
        if not RESOURCE_ID.fullmatch(self.id):
            raise InvalidResource()


@dataclass(frozen=True)
class Member:
    """Someone holding at least one of an app's roles, `member` or not, as the identity system has it."""

    user_id: UserId
    email: str | None
    roles: tuple[str, ...]
