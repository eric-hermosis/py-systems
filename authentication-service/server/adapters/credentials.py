from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession
from server.adapters.tables import usernames, passwords
from server.adapters.cryptography import Cryptography

class Credentials:
    cryptography: Cryptography
    
    def __init__(self, account_pk: int, async_session: AsyncSession) -> None:
        self.cryptography = Cryptography()
        self._account_pk = account_pk
        self._async_session = async_session 
 
    async def add(self, username: str, password: str) -> None:

        hash = await self.cryptography.hash(password)
        hmac = username.encode("utf-8")

        commands =( 
            insert(usernames).values(
                account_pk=self._account_pk,
                username_hmac=hmac,
            ),

            insert(passwords).values(
                account_pk=self._account_pk,
                password_hash=hash,
            ) 
        )

        for command in commands:
            await self._async_session.execute(command)
 

    async def verify(self, username: str, password: str) -> bool:
        hmac = username.encode("utf-8")
        query = (
            select(passwords.c.password_hash)
            .join(
                usernames,
                usernames.c.account_pk == passwords.c.account_pk,
            )
            .where(
                usernames.c.account_pk == self._account_pk,
                usernames.c.username_hmac == hmac,
            )
        )

        result = await self._async_session.execute(query)
        password_hash = result.scalar_one_or_none()

        if password_hash is None:
            return False

        return await self.cryptography.verify(
            password,
            password_hash,
        )
