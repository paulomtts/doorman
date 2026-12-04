import re
from collections.abc import Mapping
from dataclasses import dataclass, field

from app.kernel.logic.roles import MEMBER
from app.modules.apps.domain.errors import InvalidDefinition

APP_NAME = re.compile(r"[a-z][a-z0-9-]{1,39}")
WORD = re.compile(r"[a-z][a-z0-9_]{0,29}")
RESERVED_NAMES = ("doorman", "grafana", "account", "admin-cli", "broker", "realm-management", "security-admin-console")
RESERVED_TYPES = ("app", "user", "self", "this")
LOCAL_HOSTS = ("localhost", "127.0.0.1")
MOST_REDIRECTS, MOST_TYPES, MOST_ROLES, LONGEST_URI = 20, 20, 30, 255
MOST_ACTIONS, MOST_PERMISSIONS = 10, 400
ADDRESS = re.compile(r"(https?)://([A-Za-z0-9.-]+)(?::[0-9]{1,5})?(?:[/?][^\s#*\\]*)?")


@dataclass(frozen=True)
class Definition:
    """What an app says about itself: where sign-in may return, what it protects and which roles it has."""

    name: str
    redirect_uris: tuple[str, ...]
    resource_types: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    roles: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    home_url: str | None = None

    def check(self, allow_local: bool) -> None:
        if not APP_NAME.fullmatch(self.name) or any(self.name == word or self.name.startswith(f"{word}-") for word in RESERVED_NAMES):
            reserved = ", ".join(RESERVED_NAMES)
            raise InvalidDefinition(f"The name must be 2 to 40 lowercase letters, digits or hyphens, and not start with: {reserved}.")
        if not 1 <= len(self.redirect_uris) <= MOST_REDIRECTS:
            raise InvalidDefinition(f"Between 1 and {MOST_REDIRECTS} redirect URIs are needed.")
        if len(self.resource_types) > MOST_TYPES or len(self.roles) > MOST_ROLES:
            raise InvalidDefinition(f"An app may declare {MOST_TYPES} resource types and {MOST_ROLES} roles at most.")
        if sum(len(permissions) for permissions in self.roles.values()) > MOST_PERMISSIONS:
            raise InvalidDefinition(f"The roles may list {MOST_PERMISSIONS} permissions at most, all together.")
        for uri in (*self.redirect_uris, *((self.home_url,) if self.home_url else ())):
            self._check_uri(uri, allow_local)
        self._check_types()
        self._check_roles()

    def _check_uri(self, uri: str, allow_local: bool) -> None:
        address = ADDRESS.fullmatch(uri)
        scheme, host = address.groups() if address else ("", "")
        if len(uri) > LONGEST_URI or not (scheme == "https" or (allow_local and scheme == "http" and host in LOCAL_HOSTS)):
            raise InvalidDefinition(f"{uri} is not an allowed address: use HTTPS, without wildcards or fragments.")

    def _check_types(self) -> None:
        for kind, actions in self.resource_types.items():
            if not WORD.fullmatch(kind) or kind in RESERVED_TYPES or not 1 <= len(actions) <= MOST_ACTIONS:
                raise InvalidDefinition(f"Resource type '{kind}' needs a lowercase name and 1 to {MOST_ACTIONS} actions.")
            if not all(WORD.fullmatch(action) for action in actions):
                raise InvalidDefinition(f"An action of '{kind}' is not a lowercase name.")

    def _check_roles(self) -> None:
        for role, permissions in self.roles.items():
            if not WORD.fullmatch(role) or role == MEMBER:
                raise InvalidDefinition(f"'{role}' cannot be used as a role name.")
            for permission in permissions:
                kind, _, action = permission.partition(":")
                if action not in self.resource_types.get(kind, ()):
                    raise InvalidDefinition(f"Role '{role}' names the unknown permission '{permission}'.")
