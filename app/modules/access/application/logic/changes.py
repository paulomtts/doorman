from collections.abc import Iterator
from contextlib import contextmanager

from app.kernel.errors import DomainError, Unavailable
from app.modules.access.domain.errors import Interrupted, TooManyChanges
from app.modules.access.domain.published import MOST_CHANGES


def bounded(changes: int) -> None:
    """A call with lists makes at most `MOST_CHANGES` changes: ids, people times roles, roles, addresses or people."""
    if changes > MOST_CHANGES:
        raise TooManyChanges()


@contextmanager
def part_way(done: list[str] | None, writing: bool = False) -> Iterator[None]:
    """Wraps the changing part of a call with lists, after every check has passed. A failure there becomes
    `Interrupted`, which says that some changes may have been made, whenever that can be so: a dependency that failed
    may have acted first, once an entry is in `done` its change was made, and with `writing` the wrapped steps begin
    with a write, so whatever fails in them may come after one. A refusal before any change, such as the app being
    disabled while the call waited, stays as it is: nothing was changed. So does any other error before any write,
    which the caller reports as it always does. With no list (`None`) the steps belong to a call without lists, and
    every error is left as it is."""
    if done is None:
        yield
        return
    try:
        yield
    except Interrupted:
        raise
    except Unavailable as error:
        raise Interrupted(error, tuple(done)) from error
    except DomainError as error:
        if done or writing:
            raise Interrupted(error, tuple(done)) from error
        raise
    except Exception as error:
        if done or writing:
            raise Interrupted(Unavailable(), tuple(done)) from error
        raise
