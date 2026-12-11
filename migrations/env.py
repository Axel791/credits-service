import asyncio

from alembic import context
from alembic.runtime.environment import NameFilterParentNames
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool

from credits_service.bootstrap.settings import Settings
from credits_service.modules.billing.infrastructure.postgres import tables as billing_tables  # noqa: F401 -- register billing metadata
from credits_service.modules.generations.infrastructure.postgres import tables as generation_tables  # noqa: F401 -- register generation metadata
from credits_service.shared_kernel.infrastructure.postgres.orm import Base

target_metadata = Base.metadata


def include_name(name: str | None, type_: str, parent_names: NameFilterParentNames) -> bool:
    return type_ != "schema" or name in {"billing", "generations"}


def run_migrations(connection: Connection | None = None) -> None:
    context.configure(
        connection=connection,
        url=Settings().database_url.get_secret_value() if connection is None else None,
        target_metadata=target_metadata,
        include_schemas=True,
        include_name=include_name,
        literal_binds=connection is None,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_online() -> None:
    engine = create_async_engine(
        Settings().database_url.get_secret_value(), poolclass=NullPool, hide_parameters=True
    )
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations()
else:
    asyncio.run(run_online())
