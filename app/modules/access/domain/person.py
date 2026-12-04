from app.kernel.logic.roles import MEMBER
from app.modules.access.domain.errors import NotMember
from app.modules.access.domain.values import UserId


class Person:
    """An account as one app sees it: only that app's roles."""

    def __init__(self, id: UserId, enabled: bool, activated: bool, roles: frozenset[str]):
        self.id, self.enabled, self.activated, self.roles = id, enabled, activated, roles

    def may_act(self) -> bool:
        return self.enabled and MEMBER in self.roles

    def awaits_setup(self) -> bool:
        """A disabled account cannot finish a setup, so it is not sent one."""
        return self.enabled and not self.activated

    def require_member(self) -> None:
        if MEMBER not in self.roles:
            raise NotMember()
