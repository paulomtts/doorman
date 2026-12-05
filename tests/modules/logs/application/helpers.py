from unittest.mock import Mock

from app.kernel.errors import Unavailable
from app.modules.logs.application.controller import LogsController
from app.modules.logs.application.ports.data_quota import DataQuota
from app.modules.logs.application.ports.log_store import LogStore
from app.modules.logs.application.services.intake_service import IntakeService
from app.modules.logs.domain.errors import BatchInvalid, DataLimited
from tests.fakes.clock import FakeClock
from tests.fakes.logs import FakeBatchReader, FakeSenders
from tests.modules.logs.builders import NOW


def a_store(down=False, refuses=None):
    failure = Unavailable() if down else BatchInvalid(refuses) if refuses else None
    return Mock(spec=LogStore, **({"write.side_effect": failure} if failure else {}))


def a_quota(wait=None):
    return Mock(spec=DataQuota, **({"take.side_effect": DataLimited(wait)} if wait else {}))


def controller(
    batches=None, too_large=(), store=None, store_down=False, store_refuses=None, now=NOW, senders=None, reader=None, quota=None
):
    reader = reader or FakeBatchReader(batches, too_large)
    senders = senders if isinstance(senders, FakeSenders) else FakeSenders(senders)
    store = store or a_store(store_down, store_refuses)
    return LogsController(IntakeService(reader, store, FakeClock(now), senders, quota or a_quota()))
