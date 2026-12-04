import re

from app.modules.access.domain.errors import InvalidEmail

LOCAL = r"[A-Za-z0-9_+-]+(?:\.[A-Za-z0-9_+-]+)*"
LABEL = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
ADDRESS = re.compile(rf"{LOCAL}@(?:{LABEL}\.)+{LABEL}")
LONGEST_LOCAL = 64


class Email:
    def __init__(self, address: str):
        if len(address) > 254 or not ADDRESS.fullmatch(address) or address.index("@") > LONGEST_LOCAL:
            raise InvalidEmail()
        self.address = address.lower()
