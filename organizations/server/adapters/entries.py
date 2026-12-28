import builtins
from datetime import datetime
from uuid import UUID

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from organizations.server.adapters.tables import entries
from organizations.server.ports import entries as ports


class Entry:
    def __init__(self, actor: str, action: str, subject: str, created_at: datetime) -> None:
        self.actor = actor
        self.action = action
        self.subject = subject
        self.created_at = created_at


class Entries(ports.Entries):
    def __init__(self, organization_pk: int, async_session: AsyncSession) -> None:
        self._organization_pk = organization_pk
        self._async_session = async_session

    async def append(self, actor_id: UUID, actor: str, action: str, subject: str) -> None:
        command = (
            insert(entries)
            .values(organization_pk=self._organization_pk, actor_id=actor_id, actor_name=actor,
                    entry_action=action, entry_subject=subject)
        )
        await self._async_session.execute(command)

    async def list(self) -> builtins.list[ports.Entry]:
        query = (
            select(entries)
            .where(entries.columns.organization_pk == self._organization_pk)
            .order_by(entries.columns.entry_pk.desc())
            .limit(100)
        )
        result = await self._async_session.execute(query)
        return [
            Entry(actor=row.actor_name, action=row.entry_action,
                  subject=row.entry_subject, created_at=row.entry_created_at)
            for row in result
        ]
