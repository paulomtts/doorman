import pytest

from app.modules.logs.domain.errors import SenderRefused
from tests.modules.logs.builders import a_sender

CUT_OFF = 1_000


def test_an_enabled_app_s_lines_on_a_token_from_after_its_cut_off_are_taken():
    a_sender(cut_off=CUT_OFF).require_current(CUT_OFF + 1)


@pytest.mark.parametrize(
    "disabled, issued_at",
    [
        pytest.param(True, CUT_OFF + 1, id="a disabled app"),
        pytest.param(False, CUT_OFF, id="a token from the cut-off's own second"),
    ],
)
def test_lines_from_a_disabled_or_cut_off_app_are_refused(disabled, issued_at):
    with pytest.raises(SenderRefused):
        a_sender(disabled=disabled, cut_off=CUT_OFF).require_current(issued_at)
