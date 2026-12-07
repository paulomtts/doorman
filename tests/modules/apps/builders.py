import base64
import hashlib
from datetime import UTC, datetime

from app.modules.apps.contract import Accept, AppId, Branding, Definition, Endpoint

NOW = datetime(2026, 1, 1, tzinfo=UTC)
LATER = datetime(2026, 1, 2, tzinfo=UTC)
SECOND = int(NOW.timestamp())
"""The second it is now, as tokens count time."""
BILLING = AppId("billing")


PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(40))
JPEG = b"\xff\xd8\xff\xe0" + bytes(range(40))
WEBP = b"RIFF\x00\x00\x00\x00WEBPVP8 " + bytes(range(40))


def a_logo(kind="png", data=PNG):
    return f"data:image/{kind};base64," + base64.b64encode(data).decode()


def a_branding(title="Billing", logo=None, accent="#7e57c2", welcome="Pay invoices and see your plan."):
    return Branding(title, a_logo() if logo is None else logo or None, accent, welcome)


def a_definition(
    name="billing",
    redirect_uris=("https://billing.example.com/callback",),
    resource_types=None,
    roles=None,
    home_url=None,
    branding=None,
    endpoints=None,
    accepts=None,
    publishes=None,
):
    resource_types = {"invoice": ("view", "edit")} if resource_types is None else resource_types
    roles = {"viewer": ("invoice:view",), "editor": ("invoice:view", "invoice:edit")} if roles is None else roles
    return Definition(name, redirect_uris, resource_types, roles, home_url, branding, endpoints or {}, accepts or {}, publishes or {})


def a_relay(endpoints=None, accepts=None, publishes=None, **changes):
    """A definition with an endpoint, a job it accepts and an event it publishes, each replaced when given."""
    endpoints = {"jobs": Endpoint("https://billing.example.com/hooks/jobs")} if endpoints is None else endpoints
    accepts = {"print-label": Accept("jobs")} if accepts is None else accepts
    publishes = {"order-shipped": ("crm",)} if publishes is None else publishes
    return a_definition(endpoints=endpoints, accepts=accepts, publishes=publishes, **changes)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()
