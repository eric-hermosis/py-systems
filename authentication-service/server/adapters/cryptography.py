from asyncio import to_thread
from pwdlib import PasswordHash

class Cryptography:

    def __init__(self) -> None:
        self.hasher = PasswordHash.recommended()

    async def hash(self, string: str) -> bytes: 
        hashed_str = await to_thread(self.hasher.hash, string)
        return hashed_str.encode("utf-8")

    async def verify(self, string: str, hash: bytes) -> bool:  
        return await to_thread(self.hasher.verify, string, hash.decode("utf-8") ) 