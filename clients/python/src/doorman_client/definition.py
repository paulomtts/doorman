"""What an app declares to doorman, and what registering hands back."""

import base64
import os
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

IMAGES = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpeg"}


def _actions(mapping: Mapping[str, Sequence[str]]) -> dict[str, tuple[str, ...]]:
    return {name: tuple(sorted(values)) for name, values in sorted(mapping.items())}


def _image_kind(image: bytes) -> str:
    if image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        return "webp"
    for signature, kind in IMAGES.items():
        if image.startswith(signature):
            return kind
    raise ValueError("The logo must be a PNG, JPEG or WebP image.")


def _read(path: Path) -> bytes:
    """The logo file's bytes. A relative path is read from the working directory, not from the code's folder."""
    try:
        return path.read_bytes()
    except OSError as error:
        raise ValueError(
            f"The logo file {str(path)!r} could not be read ({error.strerror}). A relative path is read from the working "
            f"directory, {Path.cwd()}: give an absolute path, such as Path(__file__).parent / {str(path)!r}, or the bytes."
        ) from None


def _data_uri(logo: str | bytes | os.PathLike | None) -> str | None:
    if logo is None or (isinstance(logo, str) and logo.startswith("data:")):
        return logo
    image = logo if isinstance(logo, bytes) else _read(Path(logo))
    return f"data:image/{_image_kind(image)};base64,{base64.b64encode(image).decode()}"


@dataclass(frozen=True)
class Branding:
    """How Keycloak's sign-in pages look for this app. Every part is optional; doorman checks them all.

    Example:
        ```python
        Branding(title="Notes", logo="static/logo.png", accent="#7e57c2", welcome="Sign in to Notes")
        ```

    Attributes:
        title: Shown instead of "doorman" at the top of the page: 1 to 60 characters, not another app's name or title.
        logo: A PNG, JPEG or WebP image, at most 48 KB once base64: a file path or the bytes. It is kept as the
            `data:` URI doorman stores. A relative path is read from the working directory, not from the code's
            folder; `Path(__file__).parent / "logo.png"` reads it from beside the code.
        accent: `#RRGGBB`, for buttons, links and the card's top border; it must read on white (4.5:1 contrast).
        welcome: Up to 200 characters, shown on the sign-in page only.
    """

    title: str | None = None
    logo: str | bytes | os.PathLike | None = None
    accent: str | None = None
    welcome: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "logo", _data_uri(self.logo))

    def empty(self) -> bool:
        return self == Branding()


@dataclass(frozen=True, eq=False)
class Definition:
    """The app as doorman knows it.

    Example:
        ```python
        Definition(
            name="notes",
            redirect_uris=["http://localhost:9100/callback"],
            home_url="http://localhost:9100/",
            resources={"note": ["read", "write"], "workspace": ["create", "manage"]},
            roles={"admin": ["workspace:create", "workspace:manage"], "editor": ["note:read", "note:write"]},
            branding=Branding(title="Notes", accent="#7e57c2"),
        )
        ```

    Attributes:
        name: The app's name and client ID: 2 to 40 lowercase letters, digits or hyphens.
        redirect_uris: Where Keycloak's sign-in may return to (one at least, today). Each deployment uses one of
            them (`Doorman(redirect_uri=...)` or `DOORMAN_REDIRECT_URI`, else the first): `doorman.sessions` sends
            people back there, and its origin is the app's.
        resources: Each item type with its actions; a permission is `"<type>:<action>"`.
        roles: Each role with the permissions it gives. `member` is doorman's own and needs no declaring.
        home_url: The app's home page, shown by Keycloak.
        branding: How Keycloak's sign-in pages look for the app; without it they say "doorman".

    Two definitions are equal when doorman would store the same: the order of lists does not count.
    """

    name: str
    redirect_uris: Sequence[str] = ()
    resources: Mapping[str, Sequence[str]] = field(default_factory=dict)
    roles: Mapping[str, Sequence[str]] = field(default_factory=dict)
    home_url: str | None = None
    branding: Branding | None = None

    def __post_init__(self) -> None:
        if self.branding is not None and self.branding.empty():
            object.__setattr__(self, "branding", None)
        object.__setattr__(self, "redirect_uris", tuple(dict.fromkeys(self.redirect_uris)))
        object.__setattr__(self, "resources", _actions(self.resources))
        object.__setattr__(self, "roles", _actions(self.roles))

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Definition):
            return NotImplemented
        return self._compared() == other._compared()

    def _compared(self) -> tuple[object, ...]:
        return (self.name, sorted(self.redirect_uris), self.resources, self.roles, self.home_url, self.branding)

    def to_json(self) -> dict[str, object]:
        """The body doorman takes on `POST /apps` and `PUT /apps/self`. Branding is left out when there is none."""
        body = {
            "name": self.name,
            "redirect_uris": list(self.redirect_uris),
            "home_url": self.home_url,
            "resource_types": {kind: list(actions) for kind, actions in self.resources.items()},
            "roles": {role: list(permissions) for role, permissions in self.roles.items()},
        }
        return body | {"branding": asdict(self.branding)} if self.branding else body

    @classmethod
    def from_json(cls, body: Mapping[str, object]) -> "Definition":
        """A definition as `GET /apps/self` answers it."""
        return cls(
            name=body["name"],
            redirect_uris=body.get("redirect_uris") or (),
            resources=body.get("resource_types") or {},
            roles=body.get("roles") or {},
            home_url=body.get("home_url"),
            branding=Branding(**body["branding"]) if body.get("branding") else None,
        )


@dataclass(frozen=True)
class Registration:
    """What registering returns. `client_secret` is shown only once, here, and never in this object's `repr`."""

    client_id: str
    client_secret: str = field(repr=False)


@dataclass(frozen=True)
class RegistrationToken:
    """A one-time token that registers only the app named `name`, until `expires_at`. Hidden from `repr`."""

    name: str
    token: str = field(repr=False)
    expires_at: datetime
