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
    InUse,
    Invalid,
    Issued,
    IssueToken,
    IssueTokenResult,
    Limited,
    Missing,
    Passed,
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
        token, expires_at = self._registration.issue_token()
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
            self._registration.update(command.app, command.definition)
        except InvalidDefinition as error:
            return Invalid(error.reason)
        except AppMissing:
            return Missing()
        except StillInUse as error:
            return InUse(error.reason)
        except Unavailable:
            return Unreachable()
        return Updated()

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
            app = self._gate.authenticate(command.token)
        except CallerRefused:
            return Refused()
        except Unavailable:
            return Unreachable()
        return Admitted(app)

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
            self._gate.throttle(command.key, command.limit)
        except TooManyRequests:
            return Limited()
        return Passed()
