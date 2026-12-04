from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.errors import UnknownApp


def known(catalog: Catalog | None) -> Catalog:
    if catalog is None:
        raise UnknownApp()
    return catalog
