"""Where settings come from: an argument first, then the environment, then the `.env` file, then a default.

| Variable | Used for | Default |
|---|---|---|
| `DOORMAN_URL` | doorman's address | `http://localhost:8000` |
| `DOORMAN_REALM_URL` | Keycloak's realm, where tokens come from | `http://localhost:8080/realms/doorman` |
| `DOORMAN_ISSUER` | the issuer tokens name, when the realm is reached by another address | what the realm publishes |
| `DOORMAN_CLIENT_ID` | the app's name | the `Definition`'s name |
| `DOORMAN_CLIENT_SECRET` | the app's secret, written by `doorman register` | none |
| `DOORMAN_REDIRECT_URI` | this deployment's redirect address, one of the definition's | the definition's first |
| `DOORMAN_OPERATOR`, `DOORMAN_OPERATOR_PASSWORD` | an operator's sign-in, for `Operator` | none |
| `DOORMAN_REGISTRATION_TOKEN` | the one-time token, for `doorman register` | asked for |
"""

import os
from pathlib import Path

DOORMAN_URL = "http://localhost:8000"
REALM_URL = "http://localhost:8080/realms/doorman"
SECRET = "DOORMAN_CLIENT_SECRET"


def read_env_file(path: str | os.PathLike[str]) -> dict[str, str]:
    """The `NAME=value` lines of a `.env` file, as `uv run --env-file` and Compose read them: blank lines and `#` lines
    are skipped, `export ` is allowed, and one pair of quotes around a value is taken off. A missing file is empty."""
    try:
        text = Path(path).read_text()
    except (FileNotFoundError, NotADirectoryError):
        return {}
    found = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, _, value = line.removeprefix("export ").partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        found[name.strip()] = value
    return found


class Settings:
    """Looks a setting up: the value given, else the environment, else the `.env` file read once, else nothing."""

    def __init__(self, env_file: str | os.PathLike[str] | None):
        self._file = read_env_file(env_file) if env_file is not None else {}

    def get(self, name: str, given: str | None = None, default: str | None = None) -> str | None:
        """An empty value counts as unset."""
        for value in (given, os.environ.get(name), self._file.get(name)):
            if value:
                return value
        return default
