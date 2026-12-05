from typing import Protocol


class Quotas(Protocol):
    """Limits counted per key over a window of `seconds`. Each refusal raises `TooManyInvitations` with the seconds
    until the window ends."""

    def count(self, key: str, allowed: int, seconds: int) -> None:
        """Counts one, refused or not."""
        ...

    def take(self, key: str, allowed: int, seconds: int) -> int:
        """Counts one toward a limit that keeps only what succeeds, and returns the window to give it back in. A
        refusal counts nothing."""
        ...

    def give_back(self, key: str, window: int) -> None:
        """Gives back one taken in `window`."""
        ...
