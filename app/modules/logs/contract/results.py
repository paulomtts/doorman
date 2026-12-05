from dataclasses import dataclass


@dataclass(frozen=True)
class Stored:
    lines: int


@dataclass(frozen=True)
class Invalid:
    reason: str


@dataclass(frozen=True)
class TooLarge:
    pass


@dataclass(frozen=True)
class Limited:
    retry_after: int
    """Seconds until the minute ends."""


@dataclass(frozen=True)
class Refused:
    pass


@dataclass(frozen=True)
class Unreachable:
    pass


PushLogsResult = Stored | Invalid | TooLarge | Limited | Refused | Unreachable
