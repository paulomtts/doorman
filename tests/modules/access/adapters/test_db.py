from sqlmodel import SQLModel

from app.modules.access.adapters.db_catalogs import DbCatalogs
from app.modules.access.adapters.db_records import DbRecords
from app.modules.access.contract import Resource, UserId
from app.platform.sql import Session, open_engine
from app.platform.sql.tables.apps import AppRow
from tests.modules.access.builders import ANA, INVOICE, a_grant


def an_engine():
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return engine


def test_an_app_row_becomes_its_catalog():
    engine = an_engine()
    definition = {"home_url": None, "resource_types": {"invoice": ["view"]}, "roles": {"viewer": ["invoice:view"]}}
    with Session(engine) as session:
        session.add(AppRow(id="billing", definition=definition, client_uuid="uuid", service_account_id="a", store_id="s", model_id="m"))
        session.commit()
    catalog = DbCatalogs(engine).get("billing")
    assert (catalog.client_uuid, catalog.store_id, catalog.resource_types, catalog.roles) == (
        "uuid",
        "s",
        {"invoice": ("view",)},
        {"viewer": ("invoice:view",)},
    )
    assert DbCatalogs(engine).get("reports") is None


def test_resources_and_grants_are_kept_per_app_and_removed():
    records = DbRecords(an_engine())
    records.add_resource("billing", INVOICE)
    records.add_resource("billing", INVOICE)
    records.add_grant("billing", a_grant())
    records.add_grant("billing", a_grant())
    assert (records.has_resource("billing", INVOICE), records.has_resource("reports", INVOICE)) == (True, False)
    assert records.grants_on("billing", INVOICE) == records.grants_of("billing", ANA) == (a_grant(),)
    assert records.grants_of("reports", ANA) == ()
    records.remove_grant("billing", a_grant())
    records.remove_resource("billing", INVOICE)
    records.remove_resource("billing", INVOICE)
    assert (records.has_resource("billing", INVOICE), records.grants_of("billing", ANA)) == (False, ())


def test_grants_are_listed_only_for_the_app_item_and_person_asked_about():
    records = DbRecords(an_engine())
    bo = UserId("00000000-0000-0000-0000-00000000000b")
    mine, other_item, other_person = a_grant(), a_grant(resource=Resource("invoice", "9")), a_grant(user=bo)
    for grant in (mine, other_item, other_person):
        records.add_grant("billing", grant)
    records.add_grant("reports", mine)
    assert set(records.grants_on("billing", INVOICE)) == {mine, other_person}
    assert set(records.grants_of("billing", ANA)) == {mine, other_item}
    records.remove_grant("billing", mine)
    assert records.grants_on("reports", INVOICE) == (mine,)
