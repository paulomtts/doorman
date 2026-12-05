from app.modules.access.domain.catalog import Catalog
from app.modules.access.domain.errors import AppDisabled, UnknownApp


def known(catalog: Catalog | None) -> Catalog:
    if catalog is None:
        raise UnknownApp()
    if catalog.disabled:
        raise AppDisabled()
    return catalog


def open_to(catalog: Catalog | None, issued_at: int) -> Catalog:
    """Every change reads its catalog here while holding the app's lock, so none lands after a disable, a renewal or a
    re-enable has returned, even one that came while it waited: the app is enabled and the caller's token is newer than
    its last cut-off."""
    catalog = known(catalog)
    catalog.require_current(issued_at)
    return catalog
