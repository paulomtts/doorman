from collections.abc import Iterable

from app.kernel.errors import Unavailable
from app.kernel.logic.roles import MEMBER
from app.modules.apps.application.ports.identity import Credentials
from app.modules.apps.domain.errors import NameTaken
from app.modules.apps.domain.published import Branding, Definition
from app.platform.keycloak import KeycloakAdmin

API_AUDIENCE = "doorman-api"
ACCESS_TOKEN_SECONDS = "300"
SAME_AS_REDIRECTS = "+"
"""Keycloak's word for "the redirect URIs": sign-out may return only to an address sign-in may, the home URL among them."""
CALLBACKS = "doorman-callbacks"
"""The realm's client doorman signs in as to call apps back."""
CALLBACK_SCOPE = "callback-"
BRAND = "doorman.brand."
"""The client attributes doorman's login theme reads; only doorman writes them."""


class KeycloakIdentity:
    def __init__(self, admin: KeycloakAdmin):
        self._admin = admin

    def create(self, definition: Definition) -> Credentials:
        """The client is made disabled and enabled once its `member` role exists: Keycloak's members-only policy picks
        apps by that role, so until then it would let anyone sign in."""
        body = {
            "clientId": definition.name,
            "name": definition.name,
            "enabled": False,
            "protocol": "openid-connect",
            "publicClient": False,
            "standardFlowEnabled": True,
            "implicitFlowEnabled": False,
            "directAccessGrantsEnabled": False,
            "serviceAccountsEnabled": True,
            "fullScopeAllowed": False,
            "redirectUris": self._redirects(definition),
            "attributes": {
                "pkce.code.challenge.method": "S256",
                "access.token.lifespan": ACCESS_TOKEN_SECONDS,
                "post.logout.redirect.uris": SAME_AS_REDIRECTS,
                **self._brand(definition),
            },
            "protocolMappers": [
                self._audience("own-audience", "included.client.audience", definition.name),
                self._audience("api-audience", "included.custom.audience", API_AUDIENCE),
            ],
        }
        response = self._admin.request("POST", "/clients", json=body, accept=(409,))
        if response.status_code == 409:
            raise NameTaken()
        client = response.headers["Location"].rsplit("/", 1)[-1]
        try:
            for role in (MEMBER, *definition.roles):
                self._admin.request("POST", f"/clients/{client}/roles", json={"name": role}, accept=(409,))
            account = self._admin.request("GET", f"/clients/{client}/service-account-user").json()["id"]
            secret = self._admin.request("GET", f"/clients/{client}/client-secret").json()["value"]
            self._change(client, enabled=True)
        except Unavailable:
            self.delete(client)
            raise
        return Credentials(client, account, secret)

    def update(self, client_uuid: str, definition: Definition) -> None:
        """Changes only the redirect URIs, roles and branding, so settings an administrator made stay. Sign-out is let
        return to the redirect URIs too, for a client made before registration set it. Every brand attribute is sent,
        empty when unset: Keycloak keeps an attribute it is not sent, and removes one sent empty. Every other attribute
        is sent back as it was."""
        for role in definition.roles:
            self._admin.request("POST", f"/clients/{client_uuid}/roles", json={"name": role}, accept=(409,))
        existing = self._admin.request("GET", f"/clients/{client_uuid}/roles").json()
        for role in {item["name"] for item in existing} - {MEMBER, *definition.roles}:
            self._admin.request("DELETE", f"/clients/{client_uuid}/roles/{role}", accept=(404,))
        client = self._admin.request("GET", f"/clients/{client_uuid}").json()
        attributes = {**(client.get("attributes") or {}), "post.logout.redirect.uris": SAME_AS_REDIRECTS, **self._brand(definition)}
        changed = {**client, "redirectUris": self._redirects(definition), "attributes": attributes}
        self._admin.request("PUT", f"/clients/{client_uuid}", json=changed)

    def delete(self, client_uuid: str) -> None:
        self._admin.request("DELETE", f"/clients/{client_uuid}", accept=(404,))

    def set_enabled(self, client_uuid: str, enabled: bool) -> None:
        self._change(client_uuid, enabled=enabled)

    def renew_secret(self, client_uuid: str) -> str:
        return self._admin.request("POST", f"/clients/{client_uuid}/client-secret").json()["value"]

    def held_roles(self, client_uuid: str, roles: Iterable[str]) -> frozenset[str]:
        held = set()
        for role in roles:
            response = self._admin.request("GET", f"/clients/{client_uuid}/roles/{role}/users", params={"max": 1}, accept=(404,))
            if response.status_code != 404 and response.json():
                held.add(role)
        return frozenset(held)

    def add_callback_scope(self, name: str) -> None:
        """The optional client scope `callback-<name>` of `doorman-callbacks`, whose one mapper makes the app the token's
        audience; no other client has it, so no other may ask for it. A scope of that name is left only by a failed
        registration whose clean-up failed too, and the name is held by this app's new client now: it is made again,
        so its mapper is this one. The client is found first, so a realm without it gets no scope."""
        callbacks = self._callbacks()
        if callbacks is None:
            raise Unavailable(f"The realm has no '{CALLBACKS}' client.")
        body = {
            "name": CALLBACK_SCOPE + name,
            "protocol": "openid-connect",
            "attributes": {"include.in.token.scope": "true", "display.on.consent.screen": "false"},
            "protocolMappers": [self._audience("audience", "included.client.audience", name)],
        }
        response = self._admin.request("POST", "/client-scopes", json=body, accept=(409,))
        if response.status_code == 409:
            self.remove_callback_scope(name)
            response = self._admin.request("POST", "/client-scopes", json=body)
        scope = response.headers["Location"].rsplit("/", 1)[-1]
        self._admin.request("PUT", f"/clients/{callbacks}/optional-client-scopes/{scope}")

    def remove_callback_scope(self, name: str) -> None:
        """Unlinked from `doorman-callbacks` when the realm has that client, then deleted either way. Keycloak lists
        client scopes only all at once, so it is found by name in that list."""
        found = [scope["id"] for scope in self._admin.request("GET", "/client-scopes").json() if scope.get("name") == CALLBACK_SCOPE + name]
        callbacks = self._callbacks() if found else None
        for scope in found:
            if callbacks is not None:
                self._admin.request("DELETE", f"/clients/{callbacks}/optional-client-scopes/{scope}", accept=(404,))
            self._admin.request("DELETE", f"/client-scopes/{scope}", accept=(404,))

    def _callbacks(self) -> str | None:
        """The ID of the `doorman-callbacks` client, or `None` when the realm has none."""
        clients = self._admin.request("GET", "/clients", params={"clientId": CALLBACKS}).json()
        return clients[0]["id"] if clients else None

    def _change(self, client_uuid: str, **changes: object) -> None:
        client = self._admin.request("GET", f"/clients/{client_uuid}").json()
        self._admin.request("PUT", f"/clients/{client_uuid}", json={**client, **changes})

    def _brand(self, definition: Definition) -> dict[str, str]:
        branding = definition.branding or Branding()
        parts = {"title": branding.title, "logo": branding.logo, "accent": branding.accent, "welcome": branding.welcome}
        return {BRAND + part: value or "" for part, value in parts.items()}

    def _redirects(self, definition: Definition) -> list[str]:
        """The home URL is listed too: Keycloak only returns an invited person to a registered address."""
        home = (definition.home_url,) if definition.home_url else ()
        return list(dict.fromkeys((*definition.redirect_uris, *home)))

    def _audience(self, name: str, key: str, value: str) -> dict:
        return {
            "name": name,
            "protocol": "openid-connect",
            "protocolMapper": "oidc-audience-mapper",
            "config": {key: value, "access.token.claim": "true", "id.token.claim": "false"},
        }
