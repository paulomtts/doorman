import pytest

from app.modules.apps.domain.errors import InvalidDefinition
from tests.modules.apps.builders import a_definition


@pytest.mark.parametrize(
    "changes, allow_local",
    [
        pytest.param({}, False, id="the example definition is valid"),
        pytest.param(dict(redirect_uris=("http://localhost:9000/callback",)), True, id="local HTTP is allowed in development"),
        pytest.param(dict(home_url="https://billing.example.com/"), False, id="an HTTPS home address is allowed"),
        pytest.param(dict(name="accounting"), False, id="a name that only begins like a reserved word"),
    ],
)
def test_a_valid_definition_passes(changes, allow_local):
    a_definition(**changes).check(allow_local)


@pytest.mark.parametrize(
    "changes, allow_local",
    [
        pytest.param(dict(name="Billing"), False, id="capital letters in the name"),
        pytest.param(dict(name="doorman-service"), False, id="a name that is this service's"),
        pytest.param(dict(name="grafana"), False, id="a name already used by the stack"),
        pytest.param(dict(redirect_uris=()), False, id="no redirect address"),
        pytest.param(dict(name="billing/x"), False, id="a slash in the name"),
        pytest.param(dict(name="account"), False, id="the account client"),
        pytest.param(dict(name="admin-cli"), False, id="the admin command line client"),
        pytest.param(dict(name="realm-management"), False, id="the realm management client"),
        pytest.param(dict(name="broker"), False, id="the broker client"),
        pytest.param(dict(name="security-admin-console"), False, id="the admin console client"),
        pytest.param(dict(redirect_uris=("https://a.example.com/", "http://a.example.com/")), False, id="a bad second address"),
        pytest.param(dict(redirect_uris=("http://127.0.0.1.evil.example/cb",)), True, id="a host that only starts like this machine"),
        pytest.param(dict(redirect_uris=("https://a.example.com/" + "a" * 250,)), False, id="an address too long to store"),
        pytest.param(dict(resource_types={"invoice#x": ("view",)}, roles={}), False, id="a hash in a type name"),
        pytest.param(dict(resource_types={"self": ("view",)}, roles={}), False, id="a type the permission store reserves"),
        pytest.param(dict(resource_types={"this": ("view",)}, roles={}), False, id="another word the permission store reserves"),
        pytest.param(dict(redirect_uris=("https://a.example.com/",) * 21), False, id="too many redirect addresses"),
        pytest.param(dict(roles={f"r{n}": () for n in range(31)}), False, id="too many roles"),
        pytest.param(dict(redirect_uris=("http://localhost/cb",)), False, id="local HTTP outside development"),
        pytest.param(dict(redirect_uris=("http://evil.example.com/cb",)), True, id="remote HTTP in development"),
        pytest.param(dict(redirect_uris=("https://*.example.com/cb",)), False, id="a wildcard host"),
        pytest.param(dict(redirect_uris=("https://a.example.com/*",)), False, id="a wildcard path"),
        pytest.param(dict(redirect_uris=("https://a.example.com@evil.example/cb",)), False, id="a user part that hides the host"),
        pytest.param(dict(redirect_uris=("https://a.example.com\\@evil.example/cb",)), False, id="a backslash that hides the host"),
        pytest.param(dict(redirect_uris=("https://a.example.com/cb#x",)), False, id="a fragment"),
        pytest.param(dict(home_url="javascript:alert(1)"), False, id="a script as home address"),
        pytest.param(dict(resource_types={"user": ("view",)}, roles={}), False, id="a reserved type name"),
        pytest.param(dict(resource_types={"invoice": ()}, roles={}), False, id="a type without actions"),
        pytest.param(dict(resource_types={"invoice": tuple(f"a{n}" for n in range(11))}, roles={}), False, id="too many actions"),
        pytest.param(dict(roles={f"r{n}": ("invoice:view",) * 41 for n in range(10)}), False, id="too many permissions all together"),
        pytest.param(dict(resource_types={"invoice": ("View",)}, roles={}), False, id="a capitalised action"),
        pytest.param(dict(roles={"member": ()}), False, id="redefining the built-in role"),
        pytest.param(dict(roles={"a:b": ()}), False, id="a colon in a role name"),
        pytest.param(dict(roles={"viewer": ("invoice:delete",)}), False, id="a permission nothing declares"),
    ],
)
def test_an_invalid_definition_is_rejected(changes, allow_local):
    with pytest.raises(InvalidDefinition):
        a_definition(**changes).check(allow_local)
