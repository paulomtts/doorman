import hashlib
from datetime import UTC, datetime

from app.modules.apps.contract import AppId, Definition

NOW = datetime(2026, 1, 1, tzinfo=UTC)
LATER = datetime(2026, 1, 2, tzinfo=UTC)
BILLING = AppId("billing")


def a_definition(name="billing", redirect_uris=("https://billing.example.com/callback",), resource_types=None, roles=None, home_url=None):
    resource_types = {"invoice": ("view", "edit")} if resource_types is None else resource_types
    roles = {"viewer": ("invoice:view",), "editor": ("invoice:view", "invoice:edit")} if roles is None else roles
    return Definition(name, redirect_uris, resource_types, roles, home_url)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()
