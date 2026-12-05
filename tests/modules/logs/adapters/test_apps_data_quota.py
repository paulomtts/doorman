from unittest.mock import Mock

import pytest

from app.modules.apps.contract import Limited, Passed, Throttle
from app.modules.logs.adapters.apps_data_quota import AppsDataQuota
from app.modules.logs.domain.errors import DataLimited


def test_data_is_counted_per_app_and_minute_and_only_when_taken():
    apps = Mock(throttle=Mock(return_value=Passed(60)))
    AppsDataQuota(apps).take("billing", 1_000, 5_000)
    apps.throttle.assert_called_once_with(Throttle("logs-data:billing", 5_000, 60, amount=1_000, counts_refused=False))


def test_data_past_the_limit_says_when_to_come_back():
    with pytest.raises(DataLimited) as refused:
        AppsDataQuota(Mock(throttle=Mock(return_value=Limited(12)))).take("billing", 1_000, 5_000)
    assert refused.value.retry_after == 12
