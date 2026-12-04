from collections.abc import Iterable

from app.kernel.logic.roles import permits_on
from app.modules.apps.domain.published import Definition


def removed_roles(old: Definition, new: Definition) -> frozenset[str]:
    return frozenset(old.roles) - frozenset(new.roles)


def still_in_use(
    new: Definition, resource_types: Iterable[str], granted: Iterable[tuple[str, str]], held_roles: Iterable[str]
) -> tuple[str, ...]:
    """The reasons a new definition cannot replace the old one. `granted` holds (resource type, role) pairs of item grants."""
    reasons = {f"resource type '{kind}' has resources" for kind in resource_types if kind not in new.resource_types}
    reasons |= {f"role '{role}' is granted on '{kind}' items" for kind, role in granted if not permits_on(new.roles.get(role, ()), kind)}
    reasons |= {f"role '{role}' is held by people" for role in held_roles}
    return tuple(sorted(reasons))
