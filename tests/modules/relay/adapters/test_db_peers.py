import pytest
from sqlmodel import SQLModel

from app.kernel.errors import Unavailable
from app.modules.relay.adapters.db_peers import DbPeers
from app.platform.sql import Session, open_engine
from app.platform.sql.tables.apps import AppRow

SHOP = {
    "name": "shop",
    "redirect_uris": ["https://shop.example/back"],
    "endpoints": {
        "jobs": {"url": "https://shop.example/hooks/jobs", "pace": None},
        "billing": {"url": "https://shop.example/hooks/billing", "pace": "hooks"},
    },
    "accepts": {"print-label": {"endpoint": "jobs", "from_apps": []}, "refund": {"endpoint": "billing", "from_apps": ["billing"]}},
    "publishes": {"order-shipped": ["crm", "billing"]},
}


def peers_holding(**definitions):
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        for name, definition in definitions.items():
            session.add(
                AppRow(
                    id=name,
                    definition=definition,
                    client_uuid="u",
                    service_account_id="a",
                    store_id="s",
                    model_id="m",
                    disabled=name == "off",
                    cut_off=7 if name == "off" else None,
                )
            )
        session.commit()
    return DbPeers(engine)


def test_an_app_s_three_parts_become_its_consent():
    shop = peers_holding(shop=SHOP).get("shop")
    assert (shop.name, shop.disabled, shop.cut_off) == ("shop", False, None)
    assert (shop.takes("refund", "billing"), shop.takes("refund", "crm"), shop.takes("print-label", "shop")) == ("billing", None, "jobs")
    assert (shop.lets_hear("order-shipped", "crm"), shop.lets_hear("order-shipped", "reports")) == (True, False)
    assert (shop.address("billing"), shop.address("jobs"), shop.address("gone")) == (
        ("https://shop.example/hooks/billing", "hooks"),
        ("https://shop.example/hooks/jobs", None),
        None,
    )


def test_an_app_with_no_endpoints_takes_nothing():
    off = peers_holding(off={"name": "off", "redirect_uris": []}).get("off")
    assert (off.disabled, off.cut_off, off.takes("refund", "off"), off.lets_hear("x", "y"), off.address("jobs")) == (
        True,
        7,
        None,
        False,
        None,
    )


def test_no_row_is_none():
    assert peers_holding(shop=SHOP).get("crm") is None


def test_a_database_that_cannot_be_reached_is_unavailable(tmp_path):
    with pytest.raises(Unavailable):
        DbPeers(open_engine(f"sqlite:///{tmp_path}/missing/apps.db")).get("shop")
