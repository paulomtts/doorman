from datetime import timedelta

from sqlmodel import SQLModel, inspect

from app.modules.apps.adapters.db_app_repo import DbAppRepo
from app.modules.apps.adapters.db_rate_limiter import DbRateLimiter
from app.modules.apps.adapters.db_token_repo import DbTokenRepo
from app.modules.apps.adapters.db_usage import DbUsage
from app.modules.apps.contract import Accept, AppId, Endpoint
from app.modules.apps.domain.app import App
from app.platform.sql import Session, open_engine
from app.platform.sql.tables.apps import AppRow
from app.platform.sql.tables.resources import GrantRow, ResourceRow
from tests.modules.apps.builders import BILLING, LATER, NOW, a_branding, a_definition, a_relay


def an_engine():
    engine = open_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    return engine


def test_a_saved_app_is_read_back():
    repo = DbAppRepo(an_engine())
    repo.save(App(BILLING, a_definition(home_url="https://billing.example.com/"), "uuid", "account", "store", "model", True, 1_000))
    app = repo.get(BILLING)
    assert (app.definition, app.client_uuid, app.service_account_id, app.store_id, app.model_id, app.disabled, app.cut_off) == (
        a_definition(home_url="https://billing.example.com/"),
        "uuid",
        "account",
        "store",
        "model",
        True,
        1_000,
    )
    assert repo.get("reports") is None


def test_branding_is_read_back_exactly_as_sent():
    repo = DbAppRepo(an_engine())
    repo.save(App(BILLING, a_definition(branding=a_branding()), "uuid", "account", "store", "model"))
    assert repo.get(BILLING).definition.branding == a_branding()


def test_endpoints_accepts_and_publishes_are_read_back_exactly_as_sent():
    repo = DbAppRepo(an_engine())
    relay = a_relay(
        endpoints={"jobs": Endpoint("https://billing.example.com/hooks/jobs"), "paced": Endpoint("https://billing.example.com/p", "hooks")},
        accepts={"print-label": Accept("jobs"), "refund": Accept("paced", ("crm", "shop"))},
        publishes={"order-shipped": ("crm", "billing"), "quiet": ()},
    )
    repo.save(App(BILLING, relay, "uuid", "account", "store", "model"))
    assert repo.get(BILLING).definition == relay


def test_a_definition_stored_before_branding_reads_as_unbranded():
    engine = an_engine()
    stored = {
        "name": "billing",
        "redirect_uris": ["https://billing.example.com/callback"],
        "resource_types": {},
        "roles": {},
        "home_url": None,
    }
    with Session(engine) as session:
        session.add(AppRow(id="billing", definition=stored, client_uuid="uuid", service_account_id="a", store_id="s", model_id="m"))
        session.commit()
    definition = DbAppRepo(engine).get(BILLING).definition
    assert (definition.branding, definition.endpoints, definition.accepts, definition.publishes) == (None, {}, {}, {})


def test_names_and_titles_lists_every_app():
    repo = DbAppRepo(an_engine())
    repo.save(App(BILLING, a_definition(branding=a_branding(title="Billing desk")), "uuid", "account", "store", "model"))
    repo.save(App(AppId("reports"), a_definition(name="reports"), "uuid-2", "account-2", "store-2", "model-2"))
    assert sorted(repo.names_and_titles()) == [("billing", "Billing desk"), ("reports", None)]


def test_a_token_is_claimed_once_until_released_and_never_after_expiry():
    tokens = DbTokenRepo(an_engine())
    tokens.add("d", "billing", LATER)
    assert [tokens.claim("d", "billing", NOW), tokens.claim("d", "billing", NOW)] == [True, False]
    tokens.release("d")
    assert tokens.claim("d", "billing", LATER + timedelta(seconds=1)) is False
    assert tokens.claim("d", "billing", NOW) is True


def test_a_token_is_claimed_only_for_its_name_and_a_mismatch_leaves_it_unused():
    tokens = DbTokenRepo(an_engine())
    tokens.add("d", "billing", LATER)
    assert [tokens.claim("d", "reports", NOW), tokens.claim("d", "billing", NOW)] == [False, True]


def test_hits_are_counted_per_key_and_window():
    limiter = DbRateLimiter(an_engine())
    assert [limiter.hit("a", 1), limiter.hit("a", 1), limiter.hit("a", 2), limiter.hit("b", 1)] == [1, 2, 1, 1]


def test_an_amount_counts_as_that_many_hits_and_a_negative_one_gives_them_back():
    limiter = DbRateLimiter(an_engine())
    assert [limiter.hit("a", 1, 5), limiter.hit("a", 1, -2), limiter.hit("a", 1)] == [5, 3, 4]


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
    repo.disable(BILLING)
    repo.save(stale)
    assert (repo.get(BILLING).disabled, repo.get(BILLING).disables) == (True, 1)
    assert repo.enable(BILLING, 1) is True
    assert repo.get(BILLING).disabled is False


def test_saving_an_app_again_never_undoes_a_cut_off():
    repo = DbAppRepo(an_engine())
    stale = App(BILLING, a_definition(), "uuid", "account", "store", "model")
    repo.save(stale)
    repo.set_cut_off(BILLING, 1_000)
    repo.save(stale)
    assert repo.get(BILLING).cut_off == 1_000


def test_a_cut_off_never_moves_back():
    repo = DbAppRepo(an_engine())
    repo.save(App(BILLING, a_definition(), "uuid", "account", "store", "model"))
    for at in (2_000, 1_000):
        repo.set_cut_off(BILLING, at)
    assert repo.get(BILLING).cut_off == 2_000


def test_disabling_one_app_leaves_the_others():
    repo = DbAppRepo(an_engine())
    for id in (BILLING, AppId("reports")):
        repo.save(App(id, a_definition(), "uuid", "account", "store", "model"))
    repo.disable(BILLING)
    assert repo.get(AppId("reports")).disabled is False


def test_an_enable_never_undoes_a_disable_asked_after_it_began():
    repo = DbAppRepo(an_engine())
    repo.save(App(BILLING, a_definition(), "uuid", "account", "store", "model"))
    seen = repo.get(BILLING).disables
    repo.disable(BILLING)
    assert (repo.enable(BILLING, seen), repo.get(BILLING).disabled) == (False, True)
    assert (repo.enable(BILLING, seen + 1), repo.get(BILLING).disabled) == (True, False)


DAY_START = 1_767_225_600


def test_a_minute_window_starting_never_clears_a_days_count():
    limiter = DbRateLimiter(an_engine())
    limiter.hit("invite-day:billing", DAY_START)
    limiter.hit("app:billing", DAY_START + 23 * 3600)
    limiter.hit("app:billing", DAY_START + 23 * 3600 + 60)
    assert limiter.hit("invite-day:billing", DAY_START) == 2


def test_counts_older_than_two_days_are_cleared():
    limiter = DbRateLimiter(an_engine())
    limiter.hit("invite-day:billing", DAY_START)
    limiter.hit("app:billing", DAY_START + 2 * 86400 + 60)
    assert limiter.hit("invite-day:billing", DAY_START) == 1


def test_clearing_old_windows_keeps_every_keys_current_count():
    limiter = DbRateLimiter(an_engine())
    assert [limiter.hit("a", 5), limiter.hit("b", 5), limiter.hit("a", 5)] == [1, 1, 2]


def test_old_windows_are_found_by_an_index_not_by_reading_every_count():
    indexes = inspect(an_engine()).get_indexes("rate_limit_hits")
    assert [index["column_names"] for index in indexes] == [["window"]]
