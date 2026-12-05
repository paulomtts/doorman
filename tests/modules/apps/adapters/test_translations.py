from unittest.mock import Mock

import pytest

from app.kernel.errors import Unavailable
from app.modules.apps.adapters.jwt_token_verifier import JwtTokenVerifier
from app.modules.apps.adapters.openfga_permission_model import OpenFgaPermissionModel
from tests.modules.apps.builders import a_definition


@pytest.mark.parametrize(
    "claims, caller",
    [
        pytest.param(None, None, id="a rejected token has no caller"),
        pytest.param({"sub": "s"}, None, id="a token naming no client has no caller"),
        pytest.param({"sub": "s", "azp": "billing", "iat": 7}, ("s", "billing", frozenset(), 7), id="a token without realm roles"),
        pytest.param(
            {"sub": "s", "azp": "op", "iat": 8.5, "realm_access": {"roles": ["doorman-admin"]}},
            ("s", "op", frozenset({"doorman-admin"}), 8),
            id="realm roles and the second it was issued are carried",
        ),
    ],
)
def test_claims_become_a_caller(claims, caller):
    result = JwtTokenVerifier(Mock(decode=Mock(return_value=claims))).verify("token")
    assert (result and (result.subject, result.client_id, result.realm_roles, result.issued_at)) == caller


def test_a_definition_becomes_a_model_where_app_wide_roles_reach_every_item():
    fga = Mock(request=Mock(side_effect=[{"id": "store"}, {"authorization_model_id": "model"}]))
    definition = a_definition(resource_types={"invoice": ("view", "void")}, roles={"viewer": ("invoice:view",)})
    assert OpenFgaPermissionModel(fga).create(definition) == ("store", "model")
    types = {item["type"]: item for item in fga.request.call_args.args[2]["type_definitions"]}
    assert list(types["app"]["relations"]) == ["role_member", "role_viewer"]
    assert types["invoice"]["relations"]["can_view"] == {
        "union": {
            "child": [
                {"computedUserset": {"relation": "role_viewer"}},
                {"tupleToUserset": {"tupleset": {"relation": "parent"}, "computedUserset": {"relation": "role_viewer"}}},
            ]
        }
    }
    assert "can_void" not in types["invoice"]["relations"]


def test_a_store_is_deleted_by_its_id():
    fga = Mock()
    OpenFgaPermissionModel(fga).delete("store")
    fga.request.assert_called_once_with("DELETE", "/stores/store")


def test_a_store_whose_model_is_refused_is_removed():
    def request(method, path, body=None):
        if path.endswith("/authorization-models"):
            raise Unavailable()
        return {"id": "store"}

    fga = Mock(request=Mock(side_effect=request))
    with pytest.raises(Unavailable):
        OpenFgaPermissionModel(fga).create(a_definition())
    assert fga.request.call_args.args == ("DELETE", "/stores/store")


def test_an_action_is_granted_only_by_permissions_on_its_own_type():
    fga = Mock(request=Mock(return_value={"authorization_model_id": "model"}))
    definition = a_definition(resource_types={"invoice": ("view",), "report": ("view",)}, roles={"clerk": ("invoice:view",)})
    OpenFgaPermissionModel(fga).replace("store", definition)
    types = {item["type"]: item for item in fga.request.call_args.args[2]["type_definitions"]}
    assert "can_view" in types["invoice"]["relations"] and "can_view" not in types["report"]["relations"]
    assert "role_member" in types["invoice"]["relations"]
