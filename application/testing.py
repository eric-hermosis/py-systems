"""Disposable schemas for the API and browser suites. Import before service adapters."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from os import environ
from pathlib import Path
from uuid import uuid4

from sqlalchemy import make_url
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool
from sqlalchemy.schema import DropSchema

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = {service: f"test_{uuid4().hex}" for service in ("authentication", "authorization", "organizations")}
for service, schema in SCHEMAS.items():
    environ[f"{service.upper()}_SCHEMA"] = schema


@asynccontextmanager
async def test_engine() -> AsyncIterator[AsyncEngine]:
    url = make_url(environ["TEST_DATABASE_URI"])
    if url.database != "test_database":
        raise RuntimeError("The suite requires test_database.")
    engine = create_async_engine(
        url, poolclass=NullPool, connect_args={"server_settings": {"search_path": ",".join(SCHEMAS.values())}},
    )
    created: list[str] = []
    try:
        async with engine.connect() as connection:
            raw = await connection.get_raw_connection()
            for service, schema in SCHEMAS.items():
                sql = (ROOT / service / "init.sql").read_text()
                await raw.driver_connection.execute(sql.replace(f"{service}_schema", schema))
                created.append(schema)
        yield engine
    finally:
        try:
            async with engine.begin() as connection:
                for schema in reversed(created):
                    command = DropSchema(schema, cascade=True)
                    await connection.execute(command)
        finally:
            await engine.dispose()
