from typing import Protocol


class Callbacks(Protocol):
    def post(self, url: str, token: str, body: bytes) -> int | None:
        """Posts `body` to `url` with `token` as its bearer, once, following no redirect and reading no answer's body;
        the answer's status, or None when nothing came back in time or the address is refused (not one on the
        internet). Never writes the token or the body to a log or an error."""
        ...
