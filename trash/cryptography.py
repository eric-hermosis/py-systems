from asyncio import to_thread
from functools import cache
from secrets import token_urlsafe

from pwdlib import PasswordHash 

class Cryptography:
    hasher = PasswordHash.recommended()

    async def hash(self, password: str) -> str:
        return await to_thread(self.hasher.hash, password)

    async def verify(self, password: str, password_hash: str) -> bool:
        return await to_thread(self.hasher.verify, password, password_hash)

    @staticmethod
    @cache
    def _dummy_hash() -> str:
        return Cryptography.hasher.hash(token_urlsafe(32))

    async def dummy_verify(self, password: str) -> None:
        await self.verify(password, await to_thread(self._dummy_hash))
