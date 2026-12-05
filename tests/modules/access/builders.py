from datetime import UTC, datetime

from app.modules.access.contract import Resource, UserId
from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.grant import Grant
from app.modules.access.domain.person import Person

NOW = datetime(2026, 1, 1, tzinfo=UTC)
ANA = UserId("00000000-0000-0000-0000-00000000000a")
BO = UserId("00000000-0000-0000-0000-00000000000b")
INVOICE = Resource("invoice", "123")


def a_catalog(app="billing", home_url="https://billing.example.com/", disabled=False, cut_off=None):
    return Catalog(
        app,
        "uuid",
        "store",
        "model",
        home_url,
        {"invoice": ("view", "edit", "void"), "report": ("view",)},
        {"viewer": ("invoice:view",), "editor": ("invoice:view", "invoice:edit")},
        disabled,
        cut_off,
    )


def a_person(id=ANA, enabled=True, activated=True, roles=("member",)):
    return Person(id, enabled, activated, frozenset(roles))


def a_grant(resource=INVOICE, user=ANA, role="editor"):
    return Grant(resource, user, role)
