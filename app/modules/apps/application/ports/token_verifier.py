from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Caller:
    subject: str
    client_id: str
    realm_roles: frozenset[str] = frozenset()


class TokenVerifier(Protocol):
    def verify(self, token: str) -> Caller | None: ...
