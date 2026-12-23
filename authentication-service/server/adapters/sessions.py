from uuid import UUID, uuid4
from typing import Optional
from server.adapters.tables import sessions 
from sqlalchemy import insert, select, delete 
from sqlalchemy.ext.asyncio import AsyncSession

class Session:
    pk: int
    id: UUID 

    def __init__(self, pk: int, id: UUID, async_session: AsyncSession) -> None:
        self.pk = pk
        self.id = id
        
class Sessions:

    def __init__(self, account_pk: int, async_session: AsyncSession) -> None:
        self._account_pk = account_pk 
        self._async_session = async_session
 
    async def create(self) -> Session:
        session_id = uuid4()
        command = (
            insert(sessions)
                .values(
                    session_id=session_id,
                    account_pk=self._account_pk, 
                )
                .returning(
                    sessions.c.session_pk,
                    sessions.c.session_id,
            )
        )

        result = await self._async_session.execute(command)
        row = result.one()

        return Session(
            pk=row.session_pk,
            id=row.session_id,
            async_session=self._async_session
        )

    async def read(self, id: UUID) -> Optional[Session]:
        query = (
            select(
                sessions.c.session_pk,
                sessions.c.session_id,
            ).where(
                sessions.c.account_pk == self._account_pk,
                sessions.c.session_id == id,
            )
        )
        
        result = await self._async_session.execute(query)

        row = result.one_or_none()

        if row is None:
            return None

        return Session(
            pk=row.session_pk,
            id=row.session_id,
            async_session=self._async_session
        )

    async def delete(self, session: Session):
        command = (
            delete(sessions).where(
                sessions.c.account_pk == self._account_pk,
                sessions.c.session_pk == session.pk,
            )
        )
        await self._async_session.execute(command)
