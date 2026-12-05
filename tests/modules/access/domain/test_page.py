import pytest

from app.modules.access.domain.errors import InvalidPage, InvalidResource
from app.modules.access.domain.page import MOST_A_PAGE, Page


@pytest.mark.parametrize(
    "page, error",
    [
        pytest.param(Page("invoice", None, 0), InvalidPage, id="an empty page"),
        pytest.param(Page("invoice", None, MOST_A_PAGE + 1), InvalidPage, id="a page over the most"),
        pytest.param(Page("invoice", "a b", 10), InvalidResource, id="a place that is no item ID"),
        pytest.param(Page("invoice", "", 10), InvalidResource, id="an empty place"),
    ],
)
def test_a_page_that_cannot_be_read_is_refused(page, error):
    with pytest.raises(error):
        page.check()


@pytest.mark.parametrize(
    "page",
    [
        pytest.param(Page("invoice", None, 1), id="the first item"),
        pytest.param(Page("invoice", "123", MOST_A_PAGE), id="the most after an item"),
    ],
)
def test_a_page_within_bounds_is_read(page):
    page.check()


@pytest.mark.parametrize(
    "found, cut",
    [
        pytest.param(("1", "2", "3"), (("1", "2"), "2"), id="one more than the page says there is more, after its last"),
        pytest.param(("1", "2"), (("1", "2"), None), id="a full page with nothing after it is the last"),
        pytest.param(("1",), (("1",), None), id="a short page is the last"),
        pytest.param((), ((), None), id="nothing found is the last page"),
    ],
)
def test_a_page_is_cut_from_what_was_found(found, cut):
    assert Page("invoice", None, 2).cut(found) == cut


def test_a_page_asks_for_one_more_than_it_holds():
    assert Page("invoice", None, 2).wanted == 3
