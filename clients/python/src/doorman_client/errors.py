"""The one error the SDK raises for anything doorman, Keycloak or a token refuses, and its three named cases."""


class DoormanError(Exception):
    """doorman, or Keycloak on its behalf, refused or could not be reached.

    Attributes:
        status: The HTTP status that came back, or `None` when nothing came back (no connection, a timeout, a setting
            missing on this side).
        detail: What was refused, in doorman's words. It never holds a secret, a password or a token.
        retry_after: For `402`, `429` and `503`, the seconds doorman asked to wait before trying again, when it said.
    """

    def __init__(self, status: int | None, detail: str, retry_after: float | None = None):
        super().__init__(f"{status}: {detail}" if status is not None else detail)
        self.status, self.detail, self.retry_after = status, detail, retry_after

    def __repr__(self) -> str:
        return f"{type(self).__name__}(status={self.status!r}, detail={self.detail!r})"


class Unauthenticated(DoormanError):
    """The token is not a valid access token for this app (status 401)."""

    def __init__(self, detail: str = "The token is not valid."):
        super().__init__(401, detail)


class NoAccess(DoormanError):
    """The token is valid, but its person is not a member of this app (status 403)."""

    def __init__(self, detail: str = "This person has no role in this app."):
        super().__init__(403, detail)


class NotAllowed(DoormanError):
    """The person is a member, but doorman did not allow what `Doorman.require` asked (status 403)."""

    def __init__(self, detail: str):
        super().__init__(403, detail)
