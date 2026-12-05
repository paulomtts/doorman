from app.kernel.errors import Unavailable
from app.modules.logs.application.services.intake_service import IntakeService
from app.modules.logs.contract import Invalid, Limited, PushLogs, PushLogsResult, Refused, Stored, TooLarge, Unreachable
from app.modules.logs.domain.errors import BatchInvalid, BatchTooLarge, DataLimited, SenderRefused


class LogsController:
    def __init__(self, intake: IntakeService):
        self._intake = intake

    def push(self, command: PushLogs) -> PushLogsResult:
        try:
            lines = self._intake.push(command.app, command.body, command.issued_at)
        except SenderRefused:
            return Refused()
        except DataLimited as error:
            return Limited(error.retry_after)
        except BatchTooLarge:
            return TooLarge()
        except BatchInvalid as error:
            return Invalid(error.reason)
        except Unavailable:
            return Unreachable()
        return Stored(lines)
