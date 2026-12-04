import pytest

from app.kernel.logic.roles import permits_on


@pytest.mark.parametrize(
    "permissions, permits",
    [
        pytest.param(("invoice:view",), True, id="a permission on the type"),
        pytest.param(("invoices:view", "report:view"), False, id="only other types, even look-alikes"),
        pytest.param((), False, id="no permissions"),
    ],
)
def test_permits_on(permissions, permits):
    assert permits_on(permissions, "invoice") is permits
