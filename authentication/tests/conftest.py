from collections.abc import AsyncIterator
from os import environ, getenv
from pathlib import Path
from uuid import uuid4

from pytest_asyncio import fixture
from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import DropSchema

# The adapters bind SQL functions to their schema at import time.
TEST_SCHEMA = f"test_{uuid4().hex}"
environ["AUTHENTICATION_SCHEMA"] = TEST_SCHEMA

from server.adapters.accounts import Accounts
from server.settings import Cryptography

TEST_DATABASE_URI = getenv(
    "TEST_DATABASE_URI",
    "postgresql+asyncpg://test_user:test_password@localhost:5432/test_database",
) 

@fixture(scope="session", loop_scope="session")
async def engine() -> AsyncIterator[AsyncEngine]:
    if make_url(TEST_DATABASE_URI).database == "dev_database":
        raise RuntimeError("Use a dedicated test database, never dev_database.")
    init_sql = (Path(__file__).resolve().parents[1] / "init.sql").read_text()
    engine = create_async_engine(
        TEST_DATABASE_URI,
        poolclass=NullPool,
        connect_args={"server_settings": {"search_path": TEST_SCHEMA}},
    )

    try:
        async with engine.connect() as connection:
            raw = await connection.get_raw_connection()
            await raw.driver_connection.execute(init_sql.replace("authentication_schema", TEST_SCHEMA))

        try:
            yield engine

        finally:
            async with engine.begin() as connection:
                await connection.execute(DropSchema(TEST_SCHEMA, cascade=True))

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
    sessionmaker = async_sessionmaker(
        bind=connection, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    async with sessionmaker() as session:
        yield session


@fixture
def keys() -> Cryptography:
    return Cryptography(
        username_hmac_key=b"u" * 32,
        email_hmac_key=b"e" * 32,
        phone_hmac_key=b"p" * 32,
        code_hmac_key=b"c" * 32,
    )


@fixture
async def accounts(keys: Cryptography, session: AsyncSession) -> AsyncIterator[Accounts]:
    yield Accounts(keys, session)
