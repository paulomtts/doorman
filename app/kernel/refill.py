from dataclasses import dataclass

NEVER, STEADY, DAILY, WEEKLY, MONTHLY = "never", "steady", "daily", "weekly", "monthly"


@dataclass(frozen=True)
class Refill:
    """How a balance refills: `never`; `steady`, `amount` credits every `per` seconds; or reset to capacity at 00:00
    UTC of each day, of each Monday, or of each month's 1st."""

    mode: str = NEVER
    amount: int = 0
    per: int = 0
