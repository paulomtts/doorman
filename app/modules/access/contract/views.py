from dataclasses import dataclass

from app.modules.access.domain.values import UserId


@dataclass(frozen=True)
class GrantView:
    """A person's role on one item."""

    resource_type: str
    resource_id: str
    user_id: UserId
    role: str
