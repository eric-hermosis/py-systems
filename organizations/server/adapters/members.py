import builtins
from datetime import datetime
from uuid import UUID

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from organizations.server.adapters.tables import members
from organizations.server.ports import members as ports
from organizations.server.ports.organizations import Conflict


class Member:
    def __init__(
        self, organization_pk: int, id: UUID, account_id: UUID, name: str, email: str,
        role: str, status: str, joined_at: datetime, async_session: AsyncSession,
    ) -> None:
        self._organization_pk = organization_pk
        self.id = id
        self.account_id = account_id
        self.name = name
        self.email = email
        self.role = role
        self.status = status
        self.joined_at = joined_at
        self._async_session = async_session

    async def _change(self, role: str, status: str) -> None:
        fields = members.columns
        command = (
            update(members)
            .where(fields.organization_pk == self._organization_pk)
            .where(fields.member_id == self.id)
            .where(fields.member_status == self.status)
            .where(fields.member_role == self.role)
            .where(fields.member_role != "Owner")
            .where(fields.member_status != "removed")
            .values(member_role=role, member_status=status)
            .returning(fields.member_id)
        )
        result = await self._async_session.execute(command)
        if result.one_or_none() is None:
            raise Conflict("This membership can no longer be changed.")
        self.role = role
        self.status = status

    async def assign(self, role: str) -> None:
        if role == "Owner":
            raise Conflict("Use ownership transfer instead.")
        await self._change(role, self.status)

    async def suspend(self) -> None:
        if self.status != "active":
            raise Conflict("Only active members can be suspended.")
        await self._change(self.role, "suspended")

    async def restore(self) -> None:
        if self.status != "suspended":
            raise Conflict("Only suspended members can be restored.")
        await self._change(self.role, "active")

    async def remove(self) -> None:
        await self._change(self.role, "removed")


class Members(ports.Members):
    def __init__(self, organization_pk: int, async_session: AsyncSession) -> None:
        self._organization_pk = organization_pk
        self._async_session = async_session

    async def add(
        self, account_id: UUID, name: str, email: str, role: str, *, joined_at: datetime | None = None
    ) -> ports.Member:
        command = (
            insert(members)
            .values(
                organization_pk=self._organization_pk, account_id=account_id,
                member_name=name, member_email=email, member_role=role,
                member_joined_at=joined_at or func.statement_timestamp(),
            )
            .returning(members)
        )
        result = await self._async_session.execute(command)
        row = result.one()
        return Member(
            organization_pk=self._organization_pk, id=row.member_id, account_id=row.account_id,
            name=row.member_name, email=row.member_email, role=row.member_role,
            status=row.member_status, joined_at=row.member_joined_at, async_session=self._async_session,
        )

    async def active(self, account_id: UUID) -> ports.Member | None:
        query = (
            select(members)
            .where(members.columns.organization_pk == self._organization_pk)
            .where(members.columns.account_id == account_id)
            .where(members.columns.member_status == "active")
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None
        return Member(
            organization_pk=self._organization_pk, id=row.member_id, account_id=row.account_id,
            name=row.member_name, email=row.member_email, role=row.member_role,
            status=row.member_status, joined_at=row.member_joined_at, async_session=self._async_session,
        )

    async def list(self) -> builtins.list[ports.Member]:
        query = (
            select(members)
            .where(members.columns.organization_pk == self._organization_pk)
            .order_by(members.columns.member_pk)
        )
        result = await self._async_session.execute(query)
        return [
            Member(
                organization_pk=self._organization_pk, id=row.member_id, account_id=row.account_id,
                name=row.member_name, email=row.member_email, role=row.member_role,
                status=row.member_status, joined_at=row.member_joined_at, async_session=self._async_session,
            )
            for row in result
        ]
