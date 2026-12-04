import re
from dataclasses import dataclass

from app.modules.access.domain.errors import InvalidResource

RESOURCE_ID = re.compile(r"[A-Za-z0-9_.@|=-]{1,128}")


@dataclass(frozen=True)
class Resource:
    """One item an app protects, such as invoice 123."""

    type: str
    id: str

    def check(self) -> None:
        if not RESOURCE_ID.fullmatch(self.id):
            raise InvalidResource()
