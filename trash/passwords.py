from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import current_password_view as current, schema_functions
from server.ports.cryptography import Cryptography
from server.ports.passwords import Passwords as PasswordsPort


class Passwords:
    def __init__(self, account_pk: int, session: AsyncSession, hasher: Cryptography) -> None:
        self._pk = account_pk
        self._session = session
        self._hasher = hasher

    async def set(self, password: str) -> None:
        version = await self._session.scalar(
            select(current.columns.password_version).where(current.columns.account_pk == self._pk)
        )
        password_hash = await self._hasher.hash(password)
        await self._session.execute(
            select(schema_functions.append_password_function(self._pk, version or 0, password_hash))
        )

    async def verify_version(self, password: str) -> int | None:
        result = await self._session.execute(
            select(current.columns.password_version, current.columns.password_hash)
            .where(current.columns.account_pk == self._pk)
        )
        row = result.one_or_none()
        if row is None:
            await self._hasher.dummy_verify(password)
            return None
        if await self._hasher.verify(password, row.password_hash):
            return row.password_version
        return None
