from typing import Protocol

class Cryptography(Protocol):

    async def hash(self, string: str) -> bytes:
        ...

    async def verify(self, string: str, hash: bytes) -> bool:
        ...