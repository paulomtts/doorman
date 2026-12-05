"""Every route doorman serves, with the SDK method that calls it.

doorman's own tests (`tests/web/routes/test_sdk_coverage.py` in the doorman repository) fail when doorman serves a route this
table does not list, and the SDK's tests fail when a listed route is not called by its method. This module imports
nothing, so either side can read it.
"""

ROUTES: dict[tuple[str, str], str] = {
    ("GET", "/health"): "Doorman.health",
    ("POST", "/apps"): "Doorman.register",
    ("GET", "/apps/self"): "Definitions.read",
    ("PUT", "/apps/self"): "Definitions.update",
    ("PUT", "/resources/{kind}/{resource_id}"): "Items.register",
    ("DELETE", "/resources/{kind}/{resource_id}"): "Items.delete",
    ("PUT", "/resources/{kind}/{resource_id}/grants/{user_id}/{role}"): "Items.grant",
    ("DELETE", "/resources/{kind}/{resource_id}/grants/{user_id}/{role}"): "Items.revoke",
    ("POST", "/resources/{kind}/register"): "Items.register",
    ("POST", "/resources/{kind}/delete"): "Items.delete",
    ("POST", "/resources/{kind}/{resource_id}/grant"): "Items.grant",
    ("POST", "/resources/{kind}/{resource_id}/revoke"): "Items.revoke",
    ("POST", "/check"): "Items.can",
    ("POST", "/check/list"): "Items.visible_to",
    ("GET", "/grants"): "Items.grants",
    ("POST", "/invitations"): "Members.invite",
    ("PUT", "/users/{user_id}/roles/{role}"): "Members.add_role",
    ("DELETE", "/users/{user_id}/roles/{role}"): "Members.remove_role",
    ("POST", "/users/{user_id}/roles/add"): "Members.add_role",
    ("POST", "/users/{user_id}/roles/remove"): "Members.remove_role",
    ("POST", "/members/remove"): "Members.remove",
    ("GET", "/members"): "Members.list",
    ("POST", "/logs"): "Logs.send",
    ("PUT", "/credits"): "Credits.create",
    ("POST", "/credits/take"): "Credits.take",
    ("POST", "/credits/give"): "Credits.give",
    ("POST", "/credits/charge"): "Credits.charge",
    ("POST", "/credits/read"): "Credits.read",
    ("GET", "/credits"): "Credits.list",
    ("POST", "/credits/delete"): "Credits.delete",
    ("POST", "/jobs"): "Jobs.send",
    ("GET", "/deliveries/{id}"): "Deliveries.get",
    ("POST", "/deliveries/read"): "Deliveries.get",
    ("GET", "/deliveries"): "Deliveries.list",
    ("POST", "/deliveries/cancel"): "Deliveries.cancel",
    ("POST", "/events/{event}"): "Events.publish",
    ("PUT", "/subscriptions"): "Events.subscribe",
    ("POST", "/subscriptions/remove"): "Events.unsubscribe",
    ("GET", "/subscriptions"): "Events.subscriptions",
    ("POST", "/registration-tokens"): "Operator.issue_token",
    ("POST", "/apps/{app_id}/disable"): "Operator.disable",
    ("POST", "/apps/{app_id}/enable"): "Operator.enable",
    ("POST", "/apps/{app_id}/secret"): "Operator.renew_secret",
}
"""`(method, path template)` as doorman declares it, to `Class.method` in this package. A method that takes one value
or a list calls one route for each: the list's route takes every entry in one request."""
