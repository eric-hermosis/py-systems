from collections.abc import AsyncIterator

from pytest_asyncio import fixture
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from application.testing import test_engine as isolated_database


@fixture(scope="session", loop_scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    async with isolated_database() as engine:
        yield engine


@fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            sessions = async_sessionmaker(
                bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
            )
            async with sessions() as session:
                yield session
        finally:
            await transaction.rollback()
