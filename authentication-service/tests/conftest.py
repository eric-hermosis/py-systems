from collections.abc import AsyncIterator
from os import getenv
from uuid import uuid4

from pytest_asyncio import fixture
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import CreateSchema, DropSchema  
from server.adapters.tables import metadata
from server.adapters.accounts import Accounts

TEST_DATABASE_URI = getenv(
    "TEST_DATABASE_URI",
    "postgresql+asyncpg://test_user:test_password@localhost:5432/test_database",
) 

@fixture(scope="session", loop_scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    schema = f"test_{uuid4().hex}"
    engine = create_async_engine(
        TEST_DATABASE_URI,
        poolclass=NullPool,
        connect_args={"server_settings": {"search_path": schema}},
    )

    try:
        async with engine.begin() as connection:
            await connection.execute(CreateSchema(schema))
            await connection.run_sync(metadata.create_all)

        try:
            yield engine

        finally:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(schema, cascade=True))

    finally:
        await engine.dispose()


@fixture
async def connection(engine: AsyncEngine) -> AsyncIterator[AsyncConnection]:
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            yield connection
            
        finally:
            await transaction.rollback()


@fixture
async def session(connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    sessionmaker = async_sessionmaker(bind=connection, expire_on_commit=False)
    async with sessionmaker.begin() as session:
        yield session


@fixture
async def accounts(session: AsyncSession) -> AsyncIterator[Accounts]:
    yield Accounts(session)
