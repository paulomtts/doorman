import base64
import binascii
import re
import unicodedata
from collections.abc import Iterable, Mapping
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
LONGEST_TITLE, LONGEST_WELCOME, LARGEST_LOGO = 60, 200, 48 * 1024
"""Lengths in characters (code points); the logo in characters of base64."""
ACCENT = re.compile(r"#([0-9a-fA-F]{2})([0-9a-fA-F]{2})([0-9a-fA-F]{2})")
LEAST_CONTRAST = 4.5
LOGO = re.compile(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/]+={0,2})")
SIGNATURES = {"png": (b"\x89PNG\r\n\x1a\n",), "jpeg": (b"\xff\xd8\xff",), "webp": (b"RIFF",)}
LOOK_ALIKES = ("CYRILLIC", "GREEK")
"""Scripts with letters that look like Latin ones: a title may not mix them with Latin letters."""
HIDDEN = ("Cc", "Cf", "Zl", "Zp")
"""Control, format (such as direction overrides and zero-width spaces), line and paragraph separator characters."""


@dataclass(frozen=True)
class Branding:
    """How Keycloak's sign-in pages look for the app: a few values, never markup. Every part is optional."""

    title: str | None = None
    logo: str | None = None
    """A `data:` URI of a PNG, JPEG or WebP image."""
    accent: str | None = None
    """`#RRGGBB`, readable on white."""
    welcome: str | None = None
    """A line shown on the sign-in page only."""

    @staticmethod
    def same_words(one: str, other: str) -> bool:
        """Equal once spaces are ignored and both are folded to compatibility form (NFKC: full-width letters become
        plain ones) and to one case."""
        return Branding._folded(one) == Branding._folded(other)

    @staticmethod
    def _folded(text: str) -> str:
        return "".join(unicodedata.normalize("NFKC", text).casefold().split())

    def empty(self) -> bool:
        return self.title is None and self.logo is None and self.accent is None and self.welcome is None

    def check(self) -> None:
        if self.title is not None:
            self._check_text("title", self.title, LONGEST_TITLE)
            self._check_scripts(self.title)
            if any(self.same_words(self.title, name) for name in RESERVED_NAMES):
                raise InvalidDefinition(f"The title '{self.title}' is a name doorman keeps for itself.")
        if self.welcome is not None:
            self._check_text("welcome", self.welcome, LONGEST_WELCOME)
        if self.accent is not None:
            self._check_accent(self.accent)
        if self.logo is not None:
            self._check_logo(self.logo)

    def _check_text(self, part: str, text: str, longest: int) -> None:
        if not 1 <= len(text) <= longest or text != text.strip():
            raise InvalidDefinition(f"The {part} must be 1 to {longest} characters, without spaces around it; leave it out for none.")
        if any(unicodedata.category(character) in HIDDEN for character in text):
            raise InvalidDefinition(f"The {part} may not hold control, format or line-separator characters.")

    def _check_scripts(self, title: str) -> None:
        scripts = {unicodedata.name(letter, "").split(" ")[0] for letter in title if letter.isalpha()}
        if "LATIN" in scripts and scripts & set(LOOK_ALIKES):
            raise InvalidDefinition("The title may not mix Latin letters with Cyrillic or Greek ones.")

    def _check_accent(self, accent: str) -> None:
        found = ACCENT.fullmatch(accent)
        if not found:
            raise InvalidDefinition("The accent must be a colour written #RRGGBB.")
        red, green, blue = (self._linear(int(part, 16) / 255) for part in found.groups())
        luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
        if 1.05 / (luminance + 0.05) < LEAST_CONTRAST:
            raise InvalidDefinition(f"The accent {accent} is too light to read on white: it needs a contrast of {LEAST_CONTRAST}:1.")

    def _linear(self, channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    def _check_logo(self, logo: str) -> None:
        found = LOGO.fullmatch(logo)
        if not found or len(found.group(2)) > LARGEST_LOGO:
            raise InvalidDefinition(f"The logo must be a PNG, JPEG or WebP image, at most {LARGEST_LOGO // 1024} KB once base64.")
        kind, encoded = found.groups()
        try:
            image = base64.b64decode(encoded, validate=True)
        except binascii.Error:
            raise InvalidDefinition("The logo is not valid base64.") from None
        webp = kind != "webp" or image[8:12] == b"WEBP"
        if not image.startswith(SIGNATURES[kind]) or not webp:
            raise InvalidDefinition(f"The logo's content is not a {kind.upper()} image.")


@dataclass(frozen=True)
class Definition:
    """What an app says about itself: where sign-in may return, what it protects and which roles it has."""

    name: str
    redirect_uris: tuple[str, ...]
    resource_types: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    roles: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    home_url: str | None = None
    branding: Branding | None = None

    def __post_init__(self) -> None:
        if self.branding is not None and self.branding.empty():
            object.__setattr__(self, "branding", None)

    @staticmethod
    def check_name(name: str) -> None:
        if not APP_NAME.fullmatch(name) or any(name == word or name.startswith(f"{word}-") for word in RESERVED_NAMES):
            reserved = ", ".join(RESERVED_NAMES)
            raise InvalidDefinition(f"The name must be 2 to 40 lowercase letters, digits or hyphens, and not start with: {reserved}.")

    def check(self, allow_local: bool) -> None:
        self.check_name(self.name)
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
        if self.branding is not None:
            self.branding.check()

    @property
    def title(self) -> str | None:
        return self.branding.title if self.branding else None

    @staticmethod
    def title_holder(name: str, apps: Iterable[tuple[str, str | None]]) -> str | None:
        """The app, other than one named `name`, whose title is `name`, compared as titles are; None if there is none.
        `apps` is every app's name and title."""
        return next((other for other, title in apps if other != name and title is not None and Branding.same_words(name, title)), None)

    def require_own_title(self, apps: Iterable[tuple[str, str | None]]) -> None:
        """The title may not be another app's name or title, compared as `Branding.same_words` compares. `apps` is every app's name and
        title; the app's own is skipped."""
        title = self.title
        if title is None:
            return
        for name, other in apps:
            if name != self.name and (Branding.same_words(title, name) or (other is not None and Branding.same_words(title, other))):
                raise InvalidDefinition(f"The title '{title}' is another app's name or title.")

    def require_own_name(self, apps: Iterable[tuple[str, str | None]]) -> None:
        """A new app's name may not be another app's title, compared as titles are. `apps` is every app's name and
        title."""
        if self.title_holder(self.name, apps) is not None:
            raise InvalidDefinition(f"The name '{self.name}' is another app's title.")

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
