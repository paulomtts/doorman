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


def items(count):
    return tuple(Resource("invoice", str(number)) for number in range(count))


def answering(allowed):
    """A batch check that says yes for the items named in `allowed`, and a plain no (no field at all) for the rest."""

    def request(method, path, body):
        return {
            "result": {
                check["correlation_id"]: ({"allowed": True} if check["tuple_key"]["object"].split(":")[1] in allowed else {})
                for check in body["checks"]
            }
        }

    return Mock(request=Mock(side_effect=request))


def test_items_are_checked_in_batches_as_a_check_asks_each():
    fga = answering({"0", "51"})
    found = OpenFgaRelations(fga).allowed_among(a_catalog(), ANA, {"member", "editor"}, "edit", items(60))
    assert found == {Resource("invoice", "0"), Resource("invoice", "51")}
    sent = [call.args for call in fga.request.call_args_list]
    assert [(method, path, len(body["checks"])) for method, path, body in sent] == [
        ("POST", "/stores/store/batch-check", 50),
        ("POST", "/stores/store/batch-check", 10),
    ]
    first = sent[0][2]
    assert first["authorization_model_id"] == "model"
    assert first["checks"][0]["tuple_key"] == {"user": f"user:{ANA}", "relation": "can_edit", "object": "invoice:0"}
    assert first["checks"][0]["contextual_tuples"]["tuple_keys"] == [
        {"user": f"user:{ANA}", "relation": "role_editor", "object": "app:self"},
        {"user": f"user:{ANA}", "relation": "role_member", "object": "app:self"},
        {"user": "app:self", "relation": "parent", "object": "invoice:0"},
    ]


def test_no_items_ask_nothing():
    fga = Mock()
    assert OpenFgaRelations(fga).allowed_among(a_catalog(), ANA, {"member"}, "edit", ()) == frozenset()
    assert fga.request.call_count == 0


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"result": {}}, id="an item left unanswered"),
        pytest.param({}, id="no result at all"),
        pytest.param({"result": {"0": {"allowed": True, "error": {"message": "timeout"}}}}, id="an item that failed"),
    ],
)
def test_a_batch_with_any_item_unanswered_gives_no_answer(answer):
    fga = Mock(request=Mock(return_value=answer))
    with pytest.raises(Unavailable):
        OpenFgaRelations(fga).allowed_among(a_catalog(), ANA, {"member"}, "edit", items(1))


def test_only_a_yes_lists_an_item():
    fga = Mock(request=Mock(return_value={"result": {"0": {"allowed": "true"}, "1": {"allowed": False}}}))
    assert OpenFgaRelations(fga).allowed_among(a_catalog(), ANA, {"member"}, "edit", items(2)) == frozenset()


def test_several_actions_on_one_item_are_one_batch_asked_as_a_check_asks_each():
    def request(method, path, body):
        return {"result": {c["correlation_id"]: {"allowed": c["tuple_key"]["relation"] == "can_view"} for c in body["checks"]}}

    fga = Mock(request=Mock(side_effect=request))
    found = OpenFgaRelations(fga).allowed_actions(a_catalog(), ANA, {"member", "viewer"}, ("view", "edit"), INVOICE)
    assert found == {"view"}
    [(method, path, body)] = [call.args for call in fga.request.call_args_list]
    assert (method, path, body["authorization_model_id"]) == ("POST", "/stores/store/batch-check", "model")
    single = Mock(request=Mock(return_value={"allowed": True}))
    OpenFgaRelations(single).allows(a_catalog(), ANA, {"member", "viewer"}, "edit", INVOICE)
    asked = single.request.call_args.args[2]
    assert body["checks"][1] == {
        "tuple_key": asked["tuple_key"],
        "contextual_tuples": asked["contextual_tuples"],
        "correlation_id": "1",
    }


def test_no_actions_ask_nothing():
    fga = Mock()
    assert OpenFgaRelations(fga).allowed_actions(a_catalog(), ANA, {"member"}, (), INVOICE) == frozenset()
    assert fga.request.call_count == 0


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param({"result": {"0": {"allowed": True}}}, id="an action left unanswered"),
        pytest.param({"result": {"0": {"allowed": True}, "1": {"error": {"message": "timeout"}}}}, id="an action that failed"),
    ],
)
def test_actions_with_any_one_unanswered_give_no_answer(answer):
    fga = Mock(request=Mock(return_value=answer))
    with pytest.raises(Unavailable):
        OpenFgaRelations(fga).allowed_actions(a_catalog(), ANA, {"member"}, ("view", "edit"), INVOICE)
