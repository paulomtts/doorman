import pytest

from app.kernel.logic.cut_off import issued_after_cut_off

CUT_OFF = 1_000


@pytest.mark.parametrize(
    "issued_at, cut_off, current",
    [
        pytest.param(5, None, True, id="an app never cut off takes any token"),
        pytest.param(CUT_OFF + 1, CUT_OFF, True, id="a token from the second after the cut-off"),
        pytest.param(CUT_OFF, CUT_OFF, False, id="a token from the cut-off's own second"),
        pytest.param(CUT_OFF - 1, CUT_OFF, False, id="a token from before the cut-off"),
    ],
)
def test_issued_after_cut_off(issued_at, cut_off, current):
    assert issued_after_cut_off(issued_at, cut_off) is current
