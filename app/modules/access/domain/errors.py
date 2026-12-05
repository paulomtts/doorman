from app.kernel.errors import DomainError
from app.modules.access.domain.values import MOST_PERMISSIONS


class Rejection(DomainError):
    reason = "The request is not valid for this app."


class UnknownApp(Rejection):
    reason = "The app does not exist."


class AppDisabled(Rejection):
    reason = "The app is disabled."


class TokenCutOff(Rejection):
    reason = "The caller's token was issued before the app's last cut-off: fetch a new token."


class UnknownRole(Rejection):
    reason = "The app has no such role."


class UnknownPermission(Rejection):
    reason = "The app has no such resource type or action."


class UnknownResource(Rejection):
    reason = "The resource is not registered."


class NotMember(Rejection):
    reason = "The person is not a member of the app."


class InvalidResource(Rejection):
    reason = "A resource ID is 1 to 128 letters, digits or _ - . @ | =."


class InvalidPage(Rejection):
    reason = "A page holds 1 to 100 items."


class InvalidPermissions(Rejection):
    reason = f"A check asks about 1 to {MOST_PERMISSIONS} different permissions."


class AddressUnavailable(Rejection):
    reason = "That address cannot be invited: an account already uses it as its sign-in name."


class InvalidEmail(Rejection):
    reason = "The email address is not valid."


class TooManyChanges(Rejection):
    reason = "One call makes at most 100 changes."


class ItemTaken(Rejection):
    reason = "An item is already registered, roles are held on it, and the owner does not hold this one there."


class TooManyInvitations(DomainError):
    """A limit on invitations is reached: `retry_after` is the seconds until its window ends."""

    reason = "Too many requests."

    def __init__(self, retry_after: int):
        super().__init__()
        self.retry_after = retry_after


PART_WAY = "The call stopped part-way: some of its changes may have been made. Sending the same call again is safe."


class Interrupted(DomainError):
    """A call with a list failed after its checks had passed and it had begun to change things: `done` holds the
    entries, as given, whose change was made."""

    def __init__(self, cause: DomainError, done: tuple[str, ...]):
        super().__init__(f"{cause.reason} {PART_WAY}")
        self.cause, self.done = cause, done
