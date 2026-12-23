from uuid import UUID, uuid4
from typing import Optional
from server.adapters.tables import accounts 
from sqlalchemy import insert, select, delete 
from sqlalchemy.ext.asyncio import AsyncSession
from server.adapters.credentials import Credentials
from server.adapters.sessions import Sessions

class Account:
    pk: int
    id: UUID
    credentials: Credentials

    def __init__(self, pk: int, id: UUID, async_session: AsyncSession) -> None:
        self.pk = pk
        self.id = id
        self.credentials = Credentials(pk, async_session)
        self.sessions    = Sessions(pk, async_session)
        self._async_session = async_session

    async def save(self) -> None:
        await self._async_session.commit()

class Accounts:

    def __init__(self, async_session: AsyncSession) -> None:
        self._async_session = async_session
 
    async def create(self) -> Account:
        account_id = uuid4()
        command = (
            insert(accounts)
                .values(account_id=account_id)
                .returning(
                    accounts.c.account_pk,
                    accounts.c.account_id,
            )
        )

        result = await self._async_session.execute(command)
        row = result.one()

        return Account(
            pk=row.account_pk,
            id=row.account_id,
            async_session=self._async_session
        )

    async def read(self, id: UUID) -> Optional[Account]:
        query = (
            select(
                accounts.c.account_pk,
                accounts.c.account_id,
            ).where(accounts.c.account_id == id)
        )
        
        result = await self._async_session.execute(query)

        row = result.one_or_none()

        if row is None:
            return None

        return Account(
            pk=row.account_pk,
            id=row.account_id,
            async_session=self._async_session
        )

    async def delete(self, account: Account):
        command = (
            delete(accounts).where(
                accounts.c.account_pk == account.pk
            )
        )
        await self._async_session.execute(command)