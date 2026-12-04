from app.modules.access.domain.published import Resource
from app.modules.access.domain.values import UserId


class Grant:
    """A person holding a role on one item."""

    def __init__(self, resource: Resource, user: UserId, role: str):
        self.resource, self.user, self.role = resource, user, role

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Grant) and (self.resource, self.user, self.role) == (other.resource, other.user, other.role)

    def __hash__(self) -> int:
        return hash((self.resource, self.user, self.role))
