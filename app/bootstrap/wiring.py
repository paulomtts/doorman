import httpx

from app.bootstrap.settings import Settings
from app.kernel.locks import Locks
from app.kernel.time import Clock
from app.modules.access.adapters.apps_quotas import AppsQuotas
from app.modules.access.adapters.db_catalogs import DbCatalogs
from app.modules.access.adapters.db_records import DbRecords
from app.modules.access.adapters.keycloak_directory import KeycloakDirectory
from app.modules.access.adapters.openfga_relations import OpenFgaRelations
from app.modules.access.application.controller import AccessController
from app.modules.access.application.services.grants_service import GrantsService
from app.modules.access.application.services.membership_service import MembershipService
from app.modules.apps.adapters.db_app_repo import DbAppRepo
from app.modules.apps.adapters.db_rate_limiter import DbRateLimiter
from app.modules.apps.adapters.db_token_repo import DbTokenRepo
from app.modules.apps.adapters.db_usage import DbUsage
from app.modules.apps.adapters.jwt_token_verifier import JwtTokenVerifier
from app.modules.apps.adapters.keycloak_identity import API_AUDIENCE, KeycloakIdentity
from app.modules.apps.adapters.openfga_permission_model import OpenFgaPermissionModel
from app.modules.apps.application.controller import AppsController
from app.modules.apps.application.services.gate_service import GateService
from app.modules.apps.application.services.operations_service import OperationsService
from app.modules.apps.application.services.registration_service import RegistrationService
from app.modules.credits.adapters.db_balances import DbBalances
from app.modules.credits.application.controller import CreditsController
from app.modules.credits.application.services.balance_service import BalanceService
from app.modules.logs.adapters.apps_data_quota import AppsDataQuota
from app.modules.logs.adapters.db_senders import DbSenders
from app.modules.logs.adapters.loki_batch_reader import LokiBatchReader
from app.modules.logs.adapters.loki_log_store import LokiLogStore
from app.modules.logs.application.controller import LogsController
from app.modules.logs.application.services.intake_service import IntakeService
from app.modules.relay.adapters.db_peers import DbPeers
from app.modules.relay.adapters.db_queue import DbQueue
from app.modules.relay.adapters.db_subscriptions import DbSubscriptions
from app.modules.relay.adapters.http_callbacks import HttpCallbacks
from app.modules.relay.adapters.keycloak_callback_tokens import KeycloakCallbackTokens
from app.modules.relay.adapters.loki_outcomes import LokiOutcomes
from app.modules.relay.application.controller import RelayController
from app.modules.relay.application.services.dispatch_service import DispatchService
from app.modules.relay.application.services.sending_service import SendingService
from app.modules.relay.application.services.subscription_service import SubscriptionService
from app.platform.callbacks import CallbackTokenClient, Webhooks, webhook_client
from app.platform.keycloak import KeycloakAdmin
from app.platform.loki import Loki
from app.platform.openfga import OpenFga
from app.platform.sql import Engine
from app.platform.tokens import TokenDecoder


def build(
    settings: Settings, engine: Engine, clock: Clock, http: httpx.Client, locks: Locks
) -> tuple[AppsController, AccessController, LogsController, CreditsController, RelayController]:
    admin = KeycloakAdmin(
        http, settings.keycloak_url, settings.keycloak_realm, settings.keycloak_client_id, settings.keycloak_client_secret
    )
    fga = OpenFga(http, settings.openfga_url, settings.openfga_key)
    realm = f"realms/{settings.keycloak_realm}"
    decoder = TokenDecoder(
        f"{settings.keycloak_url}/{realm}/protocol/openid-connect/certs", f"{settings.keycloak_public_url}/{realm}", API_AUDIENCE
    )
    apps, identity = DbAppRepo(engine), KeycloakIdentity(admin)
    registration = RegistrationService(
        apps,
        DbTokenRepo(engine),
        identity,
        OpenFgaPermissionModel(fga),
        DbUsage(engine),
        clock,
        settings.allow_local_redirects,
        settings.allow_local_callbacks,
        locks,
    )
    gate = GateService(apps, JwtTokenVerifier(decoder), DbRateLimiter(engine), clock, settings.operator_client)
    catalogs, records, relations = DbCatalogs(engine), DbRecords(engine), OpenFgaRelations(fga)
    directory = KeycloakDirectory(admin, clock)
    controller = AppsController(registration, OperationsService(apps, identity, locks, clock), gate)
    access = AccessController(
        MembershipService(catalogs, directory, records, relations, locks, AppsQuotas(controller)),
        GrantsService(catalogs, directory, records, relations, locks),
    )
    loki = Loki(http, settings.loki_url)
    store = LokiLogStore(loki)
    logs = LogsController(IntakeService(LokiBatchReader(), store, clock, DbSenders(engine), AppsDataQuota(controller)))
    credits = CreditsController(BalanceService(DbBalances(engine), clock))
    tokens = CallbackTokenClient(http, settings.keycloak_url, settings.keycloak_realm, secret=None)
    webhooks = Webhooks(webhook_client(), settings.allow_local_callbacks)
    return controller, access, logs, credits, build_relay(engine, clock, http, tokens, webhooks, loki)


def build_relay(
    engine: Engine, clock: Clock, http: httpx.Client, tokens: CallbackTokenClient, webhooks: Webhooks, loki: Loki
) -> RelayController:
    """The relay, for the API and for the dispatcher alike. The API gives a token client with no secret, so it never
    holds the `doorman-callbacks` secret and asks Keycloak for no callback token: delivering is the dispatcher's.
    `http` is the shared client the others were built on; the relay's own parts call out only through them."""
    peers, queue, subscriptions, outcomes = DbPeers(engine), DbQueue(engine), DbSubscriptions(engine), LokiOutcomes(loki)
    sending = SendingService(peers, queue, subscriptions, outcomes, clock)
    dispatch = DispatchService(peers, queue, subscriptions, KeycloakCallbackTokens(tokens), HttpCallbacks(webhooks), outcomes, clock)
    return RelayController(sending, dispatch, SubscriptionService(peers, subscriptions))
