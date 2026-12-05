from unittest.mock import Mock

import pytest

from app.modules.access.adapters.apps_quotas import AppsQuotas
from app.modules.access.domain.errors import TooManyInvitations
from app.modules.apps.contract import GiveBack, GivenBack, Limited, Passed, Throttle


def test_a_count_takes_every_attempt():
    apps = Mock(throttle=Mock(return_value=Passed(60)))
    AppsQuotas(apps).count("invite:billing:abc", 3, 60)
    apps.throttle.assert_called_once_with(Throttle("invite:billing:abc", 3, 60))


def test_a_take_keeps_only_what_succeeds_and_gives_its_window():
    apps = Mock(throttle=Mock(return_value=Passed(1_767_225_600)))
    assert AppsQuotas(apps).take("invite-day:billing", 200, 86_400) == 1_767_225_600
    apps.throttle.assert_called_once_with(Throttle("invite-day:billing", 200, 86_400, counts_refused=False))


@pytest.mark.parametrize("call", [lambda quotas: quotas.count("k", 3, 60), lambda quotas: quotas.take("k", 3, 60)])
def test_a_limit_reached_says_when_to_come_back(call):
    with pytest.raises(TooManyInvitations) as refused:
        call(AppsQuotas(Mock(throttle=Mock(return_value=Limited(12)))))
    assert refused.value.retry_after == 12


def test_a_give_back_names_its_window():
    apps = Mock(give_back=Mock(return_value=GivenBack()))
    AppsQuotas(apps).give_back("invite-day:billing", 1_767_225_600)
    apps.give_back.assert_called_once_with(GiveBack("invite-day:billing", 1_767_225_600))
