from uuid import UUID, uuid4
from typing import Optional
from server.adapters.tables import emails 
from sqlalchemy import insert, select, delete 
from sqlalchemy.ext.asyncio import AsyncSession

class Email:
    pk: int
    address: str

    def __init__(self, pk: int, address: str, async_session: AsyncSession) -> None:
        self.pk = pk
        self.address = address
        
class Emails:

    def __init__(self, account_pk: int, async_session: AsyncSession) -> None:
        self._account_pk = account_pk 
        self._async_session = async_session
 
    async def create(self, address: str): 
        command = (
            insert(emails)
                .values(
                    email_address=address,
                    account_pk=self._account_pk, 
                )
                .returning(
                    emails.c.email_pk,
                    emails.c.email_address,
            )
        )

        result = await self._async_session.execute(command)
        row = result.one()

        return Email(
            pk=row.email_pk,
            address=row.email_address,
            async_session=self._async_session
        )

    async def delete(self, email: Email):
        command = (
            delete(emails).where(
                emails.c.account_pk == self._account_pk,
                emails.c.email_pk == email.pk,
            )
        )
        await self._async_session.execute(command)
