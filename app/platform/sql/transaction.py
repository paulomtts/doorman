from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import InterfaceError, OperationalError

from app.kernel.errors import Unavailable
from app.platform.sql import Engine, Session


@contextmanager
def transaction(engine: Engine) -> Iterator[Session]:
    """A session whose work is committed on exit, or rolled back when the block raises. A database that cannot be
    reached raises `Unavailable`; any other database error, such as a broken constraint, is raised as it is."""
    try:
        with Session(engine) as session:
            yield session
            session.commit()
    except (OperationalError, InterfaceError) as error:
        raise Unavailable("The database did not answer.") from error
