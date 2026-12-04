from collections.abc import Iterable

from app.kernel.errors import Unavailable
from app.kernel.logic.roles import MEMBER
from app.modules.apps.application.ports.identity import Credentials
from app.modules.apps.domain.errors import NameTaken
from app.modules.apps.domain.published import Definition
from app.platform.keycloak import KeycloakAdmin

API_AUDIENCE = "doorman-api"
ACCESS_TOKEN_SECONDS = "300"


class KeycloakIdentity:
    def __init__(self, admin: KeycloakAdmin):
        self._admin = admin

    def create(self, definition: Definition) -> Credentials:
        body = {
            "clientId": definition.name,
            "name": definition.name,
            "enabled": True,
            "protocol": "openid-connect",
            "publicClient": False,
            "standardFlowEnabled": True,
            "implicitFlowEnabled": False,
            "directAccessGrantsEnabled": False,
            "serviceAccountsEnabled": True,
            "fullScopeAllowed": False,
            "redirectUris": self._redirects(definition),
            "attributes": {"pkce.code.challenge.method": "S256", "access.token.lifespan": ACCESS_TOKEN_SECONDS},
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
        except Unavailable:
            self.delete(client)
            raise
        return Credentials(client, account, secret)

    def update(self, client_uuid: str, definition: Definition) -> None:
        """Changes only the redirect URIs and roles, so settings an administrator made, such as the login theme, stay."""
        for role in definition.roles:
            self._admin.request("POST", f"/clients/{client_uuid}/roles", json={"name": role}, accept=(409,))
        existing = self._admin.request("GET", f"/clients/{client_uuid}/roles").json()
        for role in {item["name"] for item in existing} - {MEMBER, *definition.roles}:
            self._admin.request("DELETE", f"/clients/{client_uuid}/roles/{role}", accept=(404,))
        self._change(client_uuid, redirectUris=self._redirects(definition))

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

    def _change(self, client_uuid: str, **changes: object) -> None:
        client = self._admin.request("GET", f"/clients/{client_uuid}").json()
        self._admin.request("PUT", f"/clients/{client_uuid}", json={**client, **changes})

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
