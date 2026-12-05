from collections.abc import Sequence
from dataclasses import dataclass

from app.modules.access.domain.errors import InvalidPage
from app.modules.access.domain.published import Resource

MOST_A_PAGE = 100


@dataclass(frozen=True)
class Page:
    """One page of an app's items of one type, in order of their IDs: those after `after` (from the first when it is
    None), at most `limit` of them."""

    kind: str
    after: str | None
    limit: int

    def check(self) -> None:
        if not 1 <= self.limit <= MOST_A_PAGE:
            raise InvalidPage()
        if self.after is not None:
            Resource(self.kind, self.after).check()

    @property
    def wanted(self) -> int:
        """One more than the page holds, so that what is found says whether anything comes after it."""
        return self.limit + 1

    def cut(self, found: Sequence[str]) -> tuple[tuple[str, ...], str | None]:
        """The page's items, and where the next page starts: after its last item, or None when nothing comes after."""
        page = tuple(found[: self.limit])
        return page, (page[-1] if len(found) > self.limit else None)
