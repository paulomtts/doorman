"""The person a verified token speaks for."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Principal:
    """A person whose token `Doorman.verify` accepted.

    Attributes:
        user_id: Their ID, the same in every app.
        roles: This app's roles their token carries, `member` among them. Ask `Items.can` for permissions: a token
            is only as fresh as when it was issued.
        claims: Every claim of the token.
    """

    user_id: str
    roles: frozenset[str]
    claims: dict = field(repr=False)
