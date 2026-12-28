from collections.abc import AsyncIterator
from os import environ
from pathlib import Path
from uuid import uuid4

from pytest_asyncio import fixture
from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import DropSchema

TEST_SCHEMA = f"test_{uuid4().hex}"
environ["AUTHORIZATION_SCHEMA"] = TEST_SCHEMA


@fixture(scope="session", loop_scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    url = make_url(environ["TEST_DATABASE_URI"])
    if url.database != "test_database":
        raise RuntimeError("Use the dedicated test_database")
    sql = (Path(__file__).resolve().parents[1] / "init.sql").read_text()
    engine = create_async_engine(
        url, poolclass=NullPool, connect_args={"server_settings": {"search_path": TEST_SCHEMA}},
    )
    try:
        async with engine.connect() as connection:
            raw = await connection.get_raw_connection()
            await raw.driver_connection.execute(sql.replace("authorization_schema", TEST_SCHEMA))
        try:
            yield engine
        finally:
            async with engine.begin() as connection:
                command = DropSchema(TEST_SCHEMA, cascade=True)
                await connection.execute(command)
    finally:
        await engine.dispose()


@fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    async with engine.connect() as connection:
        transaction = await connection.begin()
        try:
            sessions = async_sessionmaker(
                bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint",
            )
            async with sessions() as session:
                yield session
        finally:
            await transaction.rollback()
