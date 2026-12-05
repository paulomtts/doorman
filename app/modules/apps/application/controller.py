from app.kernel.errors import Unavailable
from app.modules.apps.application.services.gate_service import GateService
from app.modules.apps.application.services.operations_service import OperationsService
from app.modules.apps.application.services.registration_service import RegistrationService
from app.modules.apps.contract import (
    Admitted,
    Allowed,
    Authenticate,
    AuthenticateOperator,
    AuthenticateOperatorResult,
    AuthenticateResult,
    DefinitionRead,
    GiveBack,
    GiveBackResult,
    GivenBack,
    InUse,
    Invalid,
    Issued,
    IssueToken,
    IssueTokenResult,
    Limited,
    Missing,
    Passed,
    ReadDefinition,
    ReadDefinitionResult,
    Refused,
    Register,
    Registered,
    RegisterResult,
    Renewed,
    RenewSecret,
    RenewSecretResult,
    SetEnabled,
    SetEnabledResult,
    Switched,
    Taken,
    Throttle,
    ThrottleResult,
    TokenInvalid,
    Unreachable,
    Update,
    Updated,
    UpdateResult,
)
from app.modules.apps.domain.errors import (
    AppMissing,
    CallerRefused,
    InvalidDefinition,
    NameTaken,
    StillInUse,
    TokenRejected,
    TooManyRequests,
)


class AppsController:
    def __init__(self, registration: RegistrationService, operations: OperationsService, gate: GateService):
        self._registration, self._operations, self._gate = registration, operations, gate

    def issue_token(self, command: IssueToken) -> IssueTokenResult:
        try:
            token, expires_at = self._registration.issue_token(command.name)
        except InvalidDefinition as error:
            return Invalid(error.reason)
        except NameTaken as error:
            return Taken(error.reason)
        return Issued(token, expires_at)

    def register(self, command: Register) -> RegisterResult:
        try:
            app, secret = self._registration.register(command.token, command.definition)
        except InvalidDefinition as error:
            return Invalid(error.reason)
        except TokenRejected:
            return TokenInvalid()
        except NameTaken:
            return Taken()
        except Unavailable:
            return Unreachable()
        return Registered(app, secret)

    def update(self, command: Update) -> UpdateResult:
        try:
            self._registration.update(command.app, command.definition, command.issued_at)
        except InvalidDefinition as error:
            return Invalid(error.reason)
        except AppMissing:
            return Missing()
        except StillInUse as error:
            return InUse(error.reason)
        except CallerRefused:
            return Refused()
        except Unavailable:
            return Unreachable()
        return Updated()

    def read_definition(self, command: ReadDefinition) -> ReadDefinitionResult:
        try:
            definition = self._registration.definition(command.app, command.issued_at)
        except AppMissing:
            return Missing()
        except CallerRefused:
            return Refused()
        return DefinitionRead(definition)

    def set_enabled(self, command: SetEnabled) -> SetEnabledResult:
        try:
            enabled = self._operations.set_enabled(command.app, command.enabled)
        except AppMissing:
            return Missing()
        except Unavailable:
            return Unreachable()
        return Switched(enabled)

    def renew_secret(self, command: RenewSecret) -> RenewSecretResult:
        try:
            secret = self._operations.renew_secret(command.app)
        except AppMissing:
            return Missing()
        except Unavailable:
            return Unreachable()
        return Renewed(secret)

    def authenticate(self, command: Authenticate) -> AuthenticateResult:
        try:
            app, issued_at = self._gate.authenticate(command.token)
        except CallerRefused:
            return Refused()
        except Unavailable:
            return Unreachable()
        return Admitted(app, issued_at)

    def authenticate_operator(self, command: AuthenticateOperator) -> AuthenticateOperatorResult:
        try:
            self._gate.authenticate_operator(command.token)
        except CallerRefused:
            return Refused()
        except Unavailable:
            return Unreachable()
        return Allowed()

    def throttle(self, command: Throttle) -> ThrottleResult:
        try:
            window = self._gate.throttle(command.key, command.limit, command.seconds, command.amount, command.counts_refused)
        except TooManyRequests as error:
            return Limited(error.retry_after)
        return Passed(window)

    def give_back(self, command: GiveBack) -> GiveBackResult:
        self._gate.give_back(command.key, command.window)
        return GivenBack()
