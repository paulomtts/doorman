from datetime import timedelta

from sqlmodel import SQLModel

from app.modules.apps.adapters.db_app_repo import DbAppRepo
from app.modules.apps.adapters.db_rate_limiter import DbRateLimiter
from app.modules.apps.adapters.db_token_repo import DbTokenRepo
from app.modules.apps.adapters.db_usage import DbUsage
from app.modules.apps.contract import AppId
from app.modules.apps.domain.app import App
from app.platform.sql import Session, open_engine
from app.platform.sql.tables.resources import GrantRow, ResourceRow
from tests.modules.apps.builders import BILLING, LATER, NOW, a_definition


def an_engine():
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return engine


def test_a_saved_app_is_read_back():
    repo = DbAppRepo(an_engine())
    repo.save(App(BILLING, a_definition(home_url="https://billing.example.com/"), "uuid", "account", "store", "model", True))
    app = repo.get(BILLING)
    assert (app.definition, app.client_uuid, app.service_account_id, app.store_id, app.model_id, app.disabled) == (
        a_definition(home_url="https://billing.example.com/"),
        "uuid",
        "account",
        "store",
        "model",
        True,
    )
    assert repo.get("reports") is None


def test_a_token_is_claimed_once_until_released_and_never_after_expiry():
    tokens = DbTokenRepo(an_engine())
    tokens.add("d", LATER)
    assert [tokens.claim("d", NOW), tokens.claim("d", NOW)] == [True, False]
    tokens.release("d")
    assert tokens.claim("d", LATER + timedelta(seconds=1)) is False
    assert tokens.claim("d", NOW) is True


def test_hits_are_counted_per_key_and_window():
    limiter = DbRateLimiter(an_engine())
    assert [limiter.hit("a", 1), limiter.hit("a", 1), limiter.hit("a", 2), limiter.hit("b", 1)] == [1, 2, 1, 1]


def test_usage_lists_this_apps_types_and_grants_only():
    engine = an_engine()
    with Session(engine) as session:
        session.add(ResourceRow(app_id="billing", type="invoice", resource_id="1"))
        session.add(ResourceRow(app_id="reports", type="report", resource_id="1"))
        session.add(GrantRow(app_id="billing", type="invoice", resource_id="1", user_id="ana", role="editor"))
        session.add(GrantRow(app_id="reports", type="report", resource_id="1", user_id="ana", role="reader"))
        session.commit()
    usage = DbUsage(engine)
    assert (usage.resource_types(BILLING), usage.granted(BILLING)) == ({"invoice"}, {("invoice", "editor")})


def test_saving_an_app_again_never_undoes_a_disable():
    repo = DbAppRepo(an_engine())
    stale = App(BILLING, a_definition(), "uuid", "account", "store", "model")
    repo.save(stale)
    repo.set_disabled(BILLING, True)
    repo.save(stale)
    assert repo.get(BILLING).disabled is True
    repo.set_disabled(BILLING, False)
    assert repo.get(BILLING).disabled is False


def test_disabling_one_app_leaves_the_others():
    repo = DbAppRepo(an_engine())
    for id in (BILLING, AppId("reports")):
        repo.save(App(id, a_definition(), "uuid", "account", "store", "model"))
    repo.set_disabled(BILLING, True)
    assert repo.get(AppId("reports")).disabled is False


def test_clearing_old_windows_keeps_every_keys_current_count():
    limiter = DbRateLimiter(an_engine())
    assert [limiter.hit("a", 5), limiter.hit("b", 5), limiter.hit("a", 5)] == [1, 1, 2]
