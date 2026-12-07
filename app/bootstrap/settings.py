import os
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    database_url: str
    keycloak_url: str
    keycloak_public_url: str
    keycloak_realm: str
    keycloak_client_id: str
    keycloak_client_secret: str
    openfga_url: str
    openfga_key: str
    loki_url: str = "http://loki:3100"
    operator_client: str = "doorman-operator"
    allow_local_redirects: bool = False
    allow_local_callbacks: bool = False
    """An endpoint may be plain HTTP on any host, and the address it resolves to is not checked: a developer's machine only."""

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "Settings":
        return cls(
            database_url=env["DATABASE_URL"],
            keycloak_url=env["KEYCLOAK_URL"].rstrip("/"),
            keycloak_public_url=env["KEYCLOAK_PUBLIC_URL"].rstrip("/"),
            keycloak_realm=env.get("KEYCLOAK_REALM", "doorman"),
            keycloak_client_id=env.get("KEYCLOAK_CLIENT_ID", "doorman-service"),
            keycloak_client_secret=env["KEYCLOAK_CLIENT_SECRET"],
            openfga_url=env["OPENFGA_URL"].rstrip("/"),
            openfga_key=env["OPENFGA_KEY"],
            loki_url=env.get("LOKI_URL", "http://loki:3100").rstrip("/"),
            operator_client=env.get("OPERATOR_CLIENT_ID", "doorman-operator"),
            allow_local_redirects=env.get("ALLOW_LOCAL_REDIRECTS", "false").lower() == "true",
            allow_local_callbacks=env.get("ALLOW_LOCAL_CALLBACKS", "false").lower() == "true",
        )


@dataclass(frozen=True)
class DispatcherSettings:
    """What the dispatcher reads: fewer than the API, and the one secret the API never holds, that of `doorman-callbacks`."""

    database_url: str
    keycloak_url: str
    keycloak_realm: str
    callbacks_secret: str = field(repr=False)
    """The `doorman-callbacks` client's secret, which asks Keycloak for each receiver's callback token; never shown."""
    loki_url: str = "http://loki:3100"
    allow_local_callbacks: bool = False
    """An endpoint may be plain HTTP on any host, and the address it resolves to is not checked: a developer's machine only."""

    @classmethod
    def from_env(cls, env: Mapping[str, str] = os.environ) -> "DispatcherSettings":
        return cls(
            database_url=env["DATABASE_URL"],
            keycloak_url=env["KEYCLOAK_URL"].rstrip("/"),
            keycloak_realm=env.get("KEYCLOAK_REALM", "doorman"),
            callbacks_secret=env["KEYCLOAK_CALLBACKS_SECRET"],
            loki_url=env.get("LOKI_URL", "http://loki:3100").rstrip("/"),
            allow_local_callbacks=env.get("ALLOW_LOCAL_CALLBACKS", "false").lower() == "true",
        )
