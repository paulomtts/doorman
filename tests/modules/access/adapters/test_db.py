import pytest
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
        row = AppRow(id="billing", definition=definition, client_uuid="uuid", service_account_id="a", store_id="s", model_id="m", cut_off=7)
        session.add(row)
        session.add(
            AppRow(id="old", definition=definition, client_uuid="u", service_account_id="a", store_id="s", model_id="m", disabled=True)
        )
        session.commit()
    catalog = DbCatalogs(engine).get("billing")
    assert (catalog.client_uuid, catalog.store_id, catalog.resource_types, catalog.roles, catalog.disabled, catalog.cut_off) == (
        "uuid",
        "s",
        {"invoice": ("view",)},
        {"viewer": ("invoice:view",)},
        False,
        7,
    )
    assert DbCatalogs(engine).get("old").disabled is True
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


def test_items_removed_together_take_their_grants_and_nothing_else():
    records, other = DbRecords(an_engine()), Resource("invoice", "456")
    for app in ("billing", "reports"):
        for item in (INVOICE, other, Resource("invoice", "789")):
            records.add_resource(app, item)
            records.add_grant(app, a_grant(resource=item))
    records.remove_resources("billing", [INVOICE, other, Resource("invoice", "never")])
    assert [records.has_resource("billing", item) for item in (INVOICE, other, Resource("invoice", "789"))] == [False, False, True]
    assert records.grants_of("billing", ANA) == (a_grant(resource=Resource("invoice", "789")),)
    assert len(records.grants_of("reports", ANA)) == 3


def test_items_removed_together_stay_together_when_the_database_fails():
    engine = an_engine()
    records = DbRecords(engine)
    records.add_resource("billing", INVOICE)
    records.add_grant("billing", a_grant())

    def broken():
        yield INVOICE
        raise RuntimeError("the connection dropped")

    with pytest.raises(RuntimeError):
        records.remove_resources("billing", broken())
    assert (records.has_resource("billing", INVOICE), records.grants_on("billing", INVOICE)) == (True, (a_grant(),))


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


def test_every_grant_of_one_app_is_listed():
    records = DbRecords(an_engine())
    other = a_grant(resource=Resource("invoice", "9"))
    for grant in (a_grant(), other):
        records.add_grant("billing", grant)
    records.add_grant("reports", a_grant())
    assert (set(records.every_grant("billing")), records.every_grant("nobody")) == ({a_grant(), other}, ())


def test_registered_items_of_one_type_and_app_are_read_in_pages_in_order_of_id():
    records = DbRecords(an_engine())
    for item in ("b", "a", "d", "c"):
        records.add_resource("billing", Resource("invoice", item))
    records.add_resource("billing", Resource("report", "a0"))
    records.add_resource("reports", Resource("invoice", "a1"))
    assert records.items("billing", "invoice", None, 3) == ("a", "b", "c")
    assert records.items("billing", "invoice", "c", 3) == ("d",)
    assert records.items("billing", "invoice", "d", 3) == ()
    assert records.items("nobody", "invoice", None, 3) == ()


def test_items_granted_to_a_person_are_read_once_each_in_order_and_only_while_registered():
    records = DbRecords(an_engine())
    bo = UserId("00000000-0000-0000-0000-00000000000b")
    for item in ("1", "2", "3", "4"):
        records.add_resource("billing", Resource("invoice", item))
    records.add_resource("reports", Resource("invoice", "5"))
    for item, user, role in (("3", ANA, "editor"), ("3", ANA, "viewer"), ("1", ANA, "viewer"), ("2", bo, "editor"), ("4", ANA, "owner")):
        records.add_grant("billing", a_grant(resource=Resource("invoice", item), user=user, role=role))
    records.add_grant("billing", a_grant(resource=Resource("invoice", "9")))
    records.add_grant("reports", a_grant(resource=Resource("invoice", "5")))
    roles = {"viewer", "editor"}
    assert records.granted_items("billing", "invoice", ANA, roles, None, 10) == ("1", "3")
    assert records.granted_items("billing", "invoice", ANA, roles, None, 1) == ("1",)
    assert records.granted_items("billing", "invoice", ANA, roles, "1", 10) == ("3",)
    assert records.granted_items("billing", "invoice", ANA, {"editor"}, None, 10) == ("3",)
    assert records.granted_items("billing", "report", ANA, roles, None, 10) == ()
    assert records.granted_items("billing", "invoice", ANA, (), None, 10) == ()
