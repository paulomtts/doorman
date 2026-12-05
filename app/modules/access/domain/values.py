from typing import NewType

UserId = NewType("UserId", str)
"""A person's ID: the `sub` in their tokens."""

MOST_PERMISSIONS = 20
"""The most permissions one check asks about, each counted once."""
