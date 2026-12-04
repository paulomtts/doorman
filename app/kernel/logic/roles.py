from collections.abc import Iterable

MEMBER = "member"
"""The role every app has: being in the app at all."""


def permits_on(permissions: Iterable[str], kind: str) -> bool:
    """Whether a role with these permissions does anything on items of this type, so it can be granted on one."""
    return any(permission.startswith(f"{kind}:") for permission in permissions)
