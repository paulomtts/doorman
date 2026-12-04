import pytest

from app.modules.access.application.logic.catalogs import known
from app.modules.access.domain.errors import UnknownApp
from tests.modules.access.builders import a_catalog


def test_a_missing_catalog_is_an_unknown_app():
    catalog = a_catalog()
    assert known(catalog) is catalog
    with pytest.raises(UnknownApp):
        known(None)
