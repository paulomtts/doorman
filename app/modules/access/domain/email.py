import re
from hashlib import sha256

from app.modules.access.domain.errors import InvalidEmail

LOCAL = r"[A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*"
LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
ADDRESS = re.compile(rf"{LOCAL}@(?:{LABEL}\.)+{LABEL}")
LONGEST_LOCAL = 64


class Email:
    """An address that can be invited. `address` is how doorman writes it: in lower case. Every place that compares or
    counts addresses uses this, so spellings of one address are one."""

    def __init__(self, address: str):
        if len(address) > 254 or not ADDRESS.fullmatch(address) or address.index("@") > LONGEST_LOCAL:
            raise InvalidEmail()
        self.address = address.lower()

    @property
    def inbox(self) -> str:
        """The inbox the address reaches, for counting only: a `+tag` is ignored. Kept as a digest, so counts never hold
        an address."""
        local, at, domain = self.address.rpartition("@")
        return sha256(f"{local.split('+', 1)[0]}{at}{domain}".encode()).hexdigest()[:32]
