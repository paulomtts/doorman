"""Names and IDs placed in a URL path, each kept to exactly one segment; and the lists calls take in place of one value."""

from collections.abc import Iterable, Mapping
from urllib.parse import quote

from doorman_client.principal import Principal

UNSAFE = ("", ".", "..")
MOST_CHANGES = 100
"""The most changes doorman makes in one call: ids, people times roles, roles, addresses or people."""


def segment(value: object, what: str) -> str:
    """`value` escaped as one path segment. A slash is refused rather than escaped: the server decodes `%2F` before it
    routes, so an escaped slash would still split the segment. `.` and `..` are refused too, since a URL may resolve
    them. Every other character is percent-escaped, `%` itself included, so the server reads back exactly `value`."""
    if not isinstance(value, str) or value in UNSAFE or "/" in value:
        raise ValueError(f"The {what} must be text usable as one path segment: not empty, not '.' or '..', and without '/'.")
    return quote(value, safe="")


def user_id(user: "Principal | str") -> str:
    """A user given as a `Principal` or as a user ID."""
    return user.user_id if isinstance(user, Principal) else user


def item_type(permission: str) -> str:
    """The item type a permission names: `"note:read"` is about `note`."""
    if not isinstance(permission, str) or permission.count(":") != 1 or permission.startswith(":") or permission.endswith(":"):
        raise ValueError("A permission is written 'type:action', for example 'note:read'.")
    return permission.partition(":")[0]


def several(value: object) -> bool:
    """Whether a call was given a list of values rather than one. Text and a `Principal` are always one value, so a
    string is never read as a list of its characters; so is anything that cannot be walked, refused later as one."""
    return isinstance(value, Iterable) and not isinstance(value, str | Principal)


def listed(values: object, what: str) -> tuple:
    """The values of a list, in the order given. Any iterable but text, bytes or a mapping is a list."""
    if isinstance(values, str | bytes | bytearray | Mapping) or not isinstance(values, Iterable):
        raise ValueError(f"Give one {what} as text, or several as a list.")
    found = tuple(values)
    if any(isinstance(value, bytes | bytearray) for value in found):
        raise ValueError(f"Give each {what} as text.")
    return found


def within(changes: int) -> None:
    """doorman makes at most `MOST_CHANGES` changes in one call; more are refused here, before anything is sent."""
    if changes > MOST_CHANGES:
        raise ValueError(f"One call makes at most {MOST_CHANGES} changes; this one would make {changes}.")
