from asyncio import to_thread
from hashlib import sha256
from pathlib import Path
from re import fullmatch

from pwdlib import PasswordHash
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import current_password_view, schema_functions
from server.ports.passwords import Passwords as PasswordsPort


class Blocklist:
    """Offline screening against an operator's set of compromised password digests."""

    def __init__(self, path: Path) -> None:
        self._digests: set[bytes] = set()
        with path.open(encoding="ascii") as source:
            for line in source:
                if not fullmatch(r"[a-fA-F0-9]{64}", line.strip()):
                    raise ValueError("Expected one SHA-256 digest per blocklist line")
                self._digests.add(bytes.fromhex(line))
        if not self._digests:
            raise ValueError("Empty password blocklist")

    def __contains__(self, password: object) -> bool:
        return isinstance(password, str) and sha256(password.encode("utf-8")).digest() in self._digests


class Hasher:
    def __init__(self) -> None:
        self.hasher = PasswordHash.recommended()

    async def hash(self, word: str | bytes) -> str:
        return await to_thread(self.hasher.hash, word)

    async def verify(self, word: str | bytes, hash: str) -> bool:
        return await to_thread(self.hasher.verify, word, hash)


class Passwords(PasswordsPort):
    def __init__(self, account_pk: int, async_session: AsyncSession) -> None:
        self.hasher = Hasher()
        self._account_pk = account_pk
        self._async_session = async_session

    async def update(self, password: str | bytes) -> None:
        password_hash = await self.hasher.hash(password)
        current_version = (
            select(current_password_view.columns.password_version)
                .where(current_password_view.columns.account_pk == self._account_pk)
                .scalar_subquery()
        )
        
        await self._async_session.execute(
            select(
                schema_functions.append_password_function(
                    self._account_pk, func.coalesce(current_version, 0), password_hash
                )
            )
        )

    async def _verify(self, account_pk: int, password: str | bytes) -> bool: 
        dummy = current_password_view.alias("dummy")
        current = current_password_view
        query = (
            select(
                func.coalesce(current.columns.account_pk, dummy.columns.account_pk),
                func.coalesce(current.columns.password_hash, dummy.columns.password_hash),
            )
                .select_from(dummy.outerjoin(current, current.columns.account_pk == account_pk))
                .where(dummy.columns.account_pk == 0)
        )
        result = await self._async_session.execute(query)
        selected_pk, password_hash = result.one()
        matches = await self.hasher.verify(password, password_hash)
        return matches and selected_pk != 0

    async def verify(self, password: str | bytes) -> bool:
        return await self._verify(self._account_pk, password)

    async def retain(self, password: str | bytes) -> bool:
        return await self._verify(0, password)
