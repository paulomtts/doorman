from unittest.mock import Mock

import pytest

from app.modules.access.adapters.keycloak_directory import KeycloakDirectory
from tests.modules.access.builders import a_catalog


@pytest.mark.parametrize(
    "user",
    [
        pytest.param("../clients/other", id="a path that climbs out"),
        pytest.param("abc?max=100", id="a query"),
        pytest.param("", id="empty"),
        pytest.param("..", id="the parent path"),
        pytest.param("abc#x", id="a fragment"),
        pytest.param("00000000-0000-0000-0000-00000000000a/../clients", id="an account ID with a tail"),
    ],
)
def test_an_id_that_is_not_an_account_id_never_reaches_the_admin_api(user):
    admin = Mock()
    assert KeycloakDirectory(admin, Mock()).person(a_catalog(), user) is None
    assert admin.request.call_count == 0
