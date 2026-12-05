from sqlmodel import SQLModel

from app.modules.logs.adapters.db_senders import DbSenders
from app.platform.sql import Session, open_engine
from app.platform.sql.tables.apps import AppRow


def test_an_app_row_becomes_what_the_log_intake_knows_of_it():
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(
            AppRow(
                id="billing", definition={}, client_uuid="u", service_account_id="a", store_id="s", model_id="m", disabled=True, cut_off=7
            )
        )
        session.commit()
    senders = DbSenders(engine)
    sender = senders.get("billing")
    assert (sender.disabled, sender.cut_off, senders.get("reports")) == (True, 7, None)
