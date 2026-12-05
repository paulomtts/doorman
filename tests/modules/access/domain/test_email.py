import pytest

from app.modules.access.domain.email import Email
from app.modules.access.domain.errors import InvalidEmail


def test_an_address_is_written_in_lower_case():
    assert Email("Ana@Example.com").address == "ana@example.com"


@pytest.mark.parametrize(
    "one, other, same",
    [
        pytest.param("ana@example.com", "ANA@example.COM", True, id="spellings in another case"),
        pytest.param("ana@example.com", "ana+news@example.com", True, id="a tag after a plus"),
        pytest.param("ana@example.com", "bo@example.com", False, id="another inbox"),
    ],
)
def test_an_inbox_is_counted_once_whatever_the_case_or_tag(one, other, same):
    assert (Email(one).inbox == Email(other).inbox) is same


def test_an_inbox_holds_no_address():
    assert "ana" not in Email("ana@example.com").inbox


def test_a_bad_address_is_refused():
    with pytest.raises(InvalidEmail):
        Email("not-an-address")
