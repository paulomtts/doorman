import os

from alembic import context
from sqlalchemy import MetaData

from app.bootstrap.migrations.m0001_initial import TABLES
from app.platform.sql import open_engine


def target_metadata() -> MetaData:
    """The tables doorman creates on first start, so `alembic check` and `--autogenerate` compare against them."""
    metadata = MetaData()
    for table in TABLES:
        table.to_metadata(metadata)
    return metadata


def run_offline(url: str) -> None:
    """Writes the SQL to standard output instead of connecting."""
    context.configure(
        url=url,
        target_metadata=target_metadata(),
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        render_as_batch=url.startswith("sqlite"),
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online(url: str) -> None:
    engine = open_engine(url)
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=target_metadata(),
                render_as_batch=connection.dialect.name == "sqlite",
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


database_url = os.environ["DATABASE_URL"]
if context.is_offline_mode():
    run_offline(database_url)
else:
    run_online(database_url)
