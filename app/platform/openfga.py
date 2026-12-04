import logging

import httpx

from app.kernel.errors import Unavailable

logger = logging.getLogger(__name__)


class OpenFga:
    def __init__(self, http: httpx.Client, base_url: str, key: str):
        self._http, self._base_url = http, base_url
        self._headers = {"Authorization": f"Bearer {key}"}

    def request(self, method: str, path: str, json: object = None) -> dict:
        try:
            response = self._http.request(method, self._base_url + path, json=json, headers=self._headers)
        except httpx.HTTPError as error:
            logger.warning("OpenFGA did not answer %s %s: %s", method, path, type(error).__name__)
            raise Unavailable("OpenFGA did not answer.") from error
        if not response.is_success:
            logger.warning("OpenFGA answered %s to %s %s: %s", response.status_code, method, path, response.text[:300])
            raise Unavailable(f"OpenFGA answered {response.status_code} to {method} {path}.")
        return response.json() if response.content else {}
