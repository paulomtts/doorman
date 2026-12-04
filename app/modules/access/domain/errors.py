from app.kernel.errors import DomainError


class Rejection(DomainError):
    reason = "The request is not valid for this app."


class UnknownApp(Rejection):
    reason = "The app does not exist."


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


class AddressUnavailable(Rejection):
    reason = "That address cannot be invited: an account already uses it as its sign-in name."


class InvalidEmail(Rejection):
    reason = "The email address is not valid."
