import pytest

from app.modules.apps.domain.errors import InvalidDefinition
from app.modules.apps.domain.published import Branding, Definition
from tests.modules.apps.builders import JPEG, PNG, WEBP, a_branding, a_definition, a_logo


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


@pytest.mark.parametrize(
    "branding",
    [
        pytest.param(a_branding(), id="every part"),
        pytest.param(Branding(title="Notes"), id="a title alone"),
        pytest.param(Branding(accent="#000000"), id="black"),
        pytest.param(Branding(accent="#767676"), id="the lightest grey that reads on white"),
        pytest.param(Branding(title="Café Ñandú 会計"), id="letters beyond ASCII"),
        pytest.param(Branding(title="x" * 60, welcome="y" * 200), id="the longest title and welcome"),
        pytest.param(Branding(title="𝔅" * 60), id="lengths count characters, not UTF-16 units"),
        pytest.param(Branding(logo=a_logo("jpeg", JPEG)), id="a JPEG logo"),
        pytest.param(Branding(logo=a_logo("webp", WEBP)), id="a WebP logo"),
        pytest.param(Branding(logo=a_logo(data=PNG + bytes(36_000))), id="a logo just under the size cap"),
        pytest.param(Branding(title="Billing"), id="a title like the app's own name"),
        pytest.param(Branding(title="Заметки"), id="a title wholly in Cyrillic"),
        pytest.param(Branding(title="Σημειώσεις 2"), id="a title wholly in Greek"),
        pytest.param(Branding(title="Notes 会計"), id="Latin letters beside letters of a script that holds no look-alikes"),
    ],
)
def test_valid_branding_passes(branding):
    a_definition(branding=branding).check(False)


@pytest.mark.parametrize(
    "branding",
    [
        pytest.param(Branding(title=""), id="an empty title"),
        pytest.param(Branding(title="x" * 61), id="a title too long"),
        pytest.param(Branding(title=" Notes"), id="a leading space"),
        pytest.param(Branding(title="Notes "), id="a trailing space"),
        pytest.param(Branding(title="Notes\nSign in"), id="a line break"),
        pytest.param(Branding(title="Notes\u2028x"), id="a line separator"),
        pytest.param(Branding(title="Notes\u202eevil"), id="a direction override"),
        pytest.param(Branding(title="No\u200btes"), id="a zero-width space"),
        pytest.param(Branding(title="Notes\x00"), id="a control character"),
        pytest.param(Branding(welcome="y" * 201), id="a welcome too long"),
        pytest.param(Branding(welcome=""), id="an empty welcome"),
        pytest.param(Branding(title="Doorman"), id="this service's name"),
        pytest.param(Branding(title="Graf ana"), id="a reserved name with a space"),
        pytest.param(Branding(title="ADMIN-CLI"), id="a reserved client in capitals"),
        pytest.param(Branding(title="ｄｏｏｒｍａｎ"), id="a reserved name in full-width letters"),
        pytest.param(Branding(title="d\u043e\u043erman"), id="a reserved name with Cyrillic look-alikes"),
        pytest.param(Branding(title="N\u03bftes"), id="Latin letters mixed with a Greek one"),
        pytest.param(Branding(accent="#fff"), id="a short colour"),
        pytest.param(Branding(accent="red"), id="a colour name"),
        pytest.param(Branding(accent="#7e57c2; }"), id="something after the colour"),
        pytest.param(Branding(accent="#ffff00"), id="a colour too light to read on white"),
        pytest.param(Branding(accent="#777777"), id="a grey just too light"),
        pytest.param(Branding(logo="https://example.com/logo.png"), id="an address as logo"),
        pytest.param(Branding(logo="data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="), id="an SVG logo"),
        pytest.param(Branding(logo=a_logo("png", JPEG)), id="a JPEG said to be a PNG"),
        pytest.param(Branding(logo=a_logo("webp", b"RIFF\x00\x00\x00\x00WAVEfmt " + bytes(9))), id="a RIFF file that is not WebP"),
        pytest.param(Branding(logo="data:image/png;base64,iVBORw0KGgo!"), id="a logo that is not base64"),
        pytest.param(Branding(logo="data:image/png;base64, iVBORw0KGgoAAAA"), id="a space in the base64"),
        pytest.param(Branding(logo=a_logo(data=PNG + bytes(37_000))), id="a logo over 48 KB once base64"),
        pytest.param(Branding(logo="data:image/png;base64,"), id="an empty logo"),
    ],
)
def test_invalid_branding_is_rejected(branding):
    with pytest.raises(InvalidDefinition):
        a_definition(branding=branding).check(False)


def test_branding_with_nothing_set_is_no_branding():
    assert a_definition(branding=Branding()).branding is None


@pytest.mark.parametrize(
    "title, others, clashes",
    [
        pytest.param("Billing", [("reports", None), ("wiki", "Team wiki")], False, id="a title nobody else has"),
        pytest.param("Reports", [("reports", None)], True, id="another app's name"),
        pytest.param("team  WIKI", [("wiki", "Team wiki")], True, id="another app's title, ignoring case and spaces"),
        pytest.param("Billing", [("billing", "Billing")], False, id="the app's own earlier title"),
        pytest.param("ｔｅａｍ ｗｉｋｉ", [("wiki", "Team wiki")], True, id="another app's title in full-width letters"),
        pytest.param("ﬁles", [("files", None)], True, id="another app's name written with a ligature"),
    ],
)
def test_a_title_may_not_be_another_apps(title, others, clashes):
    definition = a_definition(branding=Branding(title=title))
    if clashes:
        with pytest.raises(InvalidDefinition):
            definition.require_own_title(others)
    else:
        definition.require_own_title(others)


@pytest.mark.parametrize(
    "others, clashes",
    [
        pytest.param([("reports", "Monthly reports")], False, id="a name nobody holds as a title"),
        pytest.param([("reports", "BILLING")], True, id="another app's title"),
        pytest.param([("reports", "ｂｉｌｌｉｎｇ")], True, id="another app's title in full-width letters"),
    ],
)
def test_a_new_name_may_not_be_another_apps_title(others, clashes):
    definition = a_definition()
    if clashes:
        with pytest.raises(InvalidDefinition):
            definition.require_own_name(others)
    else:
        definition.require_own_name(others)


@pytest.mark.parametrize(
    "others, holder",
    [
        pytest.param([("reports", "Monthly reports"), ("billing", "Billing")], None, id="nobody but the app of that name"),
        pytest.param([("wiki", None), ("reports", "BILLING")], "reports", id="the app whose title it is"),
    ],
)
def test_the_app_holding_a_name_as_its_title_is_found(others, holder):
    assert Definition.title_holder("billing", others) == holder
