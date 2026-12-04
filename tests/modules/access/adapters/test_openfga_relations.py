from unittest.mock import Mock

import httpx
import pytest

from app.kernel.errors import Unavailable
from app.modules.access.adapters.openfga_relations import OpenFgaRelations
from app.modules.access.contract import Resource
from app.platform.openfga import OpenFga
from tests.modules.access.builders import ANA, INVOICE, a_catalog, a_grant

TUPLE = {"user": f"user:{ANA}", "relation": "role_editor", "object": "invoice:123"}


def test_a_check_asks_with_app_wide_roles_as_context():
    fga = Mock(request=Mock(return_value={"allowed": True}))
    assert OpenFgaRelations(fga).allows(a_catalog(), ANA, {"member"}, "edit", INVOICE) is True
    method, path, body = fga.request.call_args.args
    assert (method, path, body["authorization_model_id"]) == ("POST", "/stores/store/check", "model")
    assert body["tuple_key"] == {"user": f"user:{ANA}", "relation": "can_edit", "object": "invoice:123"}
    assert body["contextual_tuples"]["tuple_keys"] == [
        {"user": f"user:{ANA}", "relation": "role_member", "object": "app:self"},
        {"user": "app:self", "relation": "parent", "object": "invoice:123"},
    ]


def test_writes_and_deletes_are_repeatable():
    fga = Mock()
    relations = OpenFgaRelations(fga)
    relations.write(a_catalog(), a_grant())
    relations.delete(a_catalog(), [a_grant()])
    bodies = [call.args[2] for call in fga.request.call_args_list]
    assert bodies[0]["writes"] == {"tuple_keys": [TUPLE], "on_duplicate": "ignore"}
    assert bodies[1]["deletes"] == {"tuple_keys": [TUPLE], "on_missing": "ignore"}


def test_deleting_nothing_calls_nothing():
    fga = Mock()
    OpenFgaRelations(fga).delete(a_catalog(), [])
    assert fga.request.call_count == 0


@pytest.mark.parametrize("answer", [pytest.param({}, id="no answer"), pytest.param({"allowed": False}, id="a no")])
def test_only_a_yes_allows(answer):
    fga = Mock(request=Mock(return_value=answer))
    assert OpenFgaRelations(fga).allows(a_catalog(), ANA, {"member"}, "edit", INVOICE) is False


def test_many_deletions_are_all_sent():
    fga = Mock()
    grants = [a_grant(resource=Resource("invoice", str(number))) for number in range(101)]
    OpenFgaRelations(fga).delete(a_catalog(), grants)
    sent = [len(call.args[2]["deletes"]["tuple_keys"]) for call in fga.request.call_args_list]
    assert sent == [100, 1]


@pytest.mark.parametrize(
    "handle",
    [
        pytest.param(lambda request: httpx.Response(400, json={"allowed": True}), id="an error status"),
        pytest.param(None, id="no connection"),
    ],
)
def test_a_permission_store_that_fails_gives_no_answer(handle):
    def respond(request):
        if handle is None:
            raise httpx.ConnectError("down")
        return handle(request)

    fga = OpenFga(httpx.Client(transport=httpx.MockTransport(respond)), "http://fga", "key")
    with pytest.raises(Unavailable):
        OpenFgaRelations(fga).allows(a_catalog(), ANA, {"member"}, "edit", INVOICE)
