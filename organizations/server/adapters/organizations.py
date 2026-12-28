import builtins
from uuid import UUID

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from organizations.server.adapters.entries import Entries
from organizations.server.adapters.invitations import Invitations, fingerprint, pending
from organizations.server.adapters.members import Members
from organizations.server.adapters.tables import invitations, members, organizations
from organizations.server.ports import organizations as ports
from organizations.server.ports.members import Member


class Organization:
    def __init__(self, pk: int, id: UUID, name: str, async_session: AsyncSession) -> None:
        self.id = id
        self.name = name
        self.members = Members(pk, async_session)
        self.invitations = Invitations(pk, async_session)
        self.entries = Entries(pk, async_session)
        self._pk = pk
        self._async_session = async_session

    async def rename(self, name: str) -> None:
        command = (
            update(organizations)
            .where(organizations.columns.organization_pk == self._pk)
            .values(organization_name=name)
        )
        await self._async_session.execute(command)
        self.name = name

    async def transfer(self, owner: Member, successor: Member) -> None:
        fields = members.columns
        for target, previous, new in ((owner, "Owner", "Admin"), (successor, successor.role, "Owner")):
            command = (
                update(members)
                .where(fields.organization_pk == self._pk)
                .where(fields.member_id == target.id)
                .where(fields.member_role == previous)
                .where(fields.member_status == "active")
                .values(member_role=new)
                .returning(fields.member_id)
            )
            result = await self._async_session.execute(command)
            if result.one_or_none() is None:
                raise ports.Conflict("Ownership changed. Refresh the directory.")
        owner.role = "Admin"
        successor.role = "Owner"

    async def save(self) -> None:
        await self._async_session.commit()


class Organizations(ports.Organizations):
    def __init__(self, async_session: AsyncSession) -> None:
        self._async_session = async_session

    async def create(self, name: str) -> ports.Organization:
        command = (
            insert(organizations)
            .values(organization_name=name)
            .returning(organizations)
        )
        result = await self._async_session.execute(command)
        row = result.one()
        return Organization(
            pk=row.organization_pk, id=row.organization_id, name=row.organization_name,
            async_session=self._async_session,
        )

    async def read(self, id: UUID, *, write: bool = False) -> ports.Organization | None:
        query = (
            select(organizations)
            .where(organizations.columns.organization_id == id)
            .with_for_update(read=not write)
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None
        return Organization(
            pk=row.organization_pk, id=row.organization_id, name=row.organization_name,
            async_session=self._async_session,
        )

    async def invited(self, code: str) -> ports.Organization | None:
        query = (
            select(organizations)
            .join(invitations)
            .where(invitations.columns.invitation_hash == fingerprint(code))
            .where(pending())
            .with_for_update(of=organizations)
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None
        return Organization(
            pk=row.organization_pk, id=row.organization_id, name=row.organization_name,
            async_session=self._async_session,
        )

    async def list(self, account_id: UUID) -> builtins.list[ports.Organization]:
        query = (
            select(organizations)
            .join(members)
            .where(members.columns.account_id == account_id)
            .where(members.columns.member_status == "active")
            .order_by(organizations.columns.organization_pk)
        )
        result = await self._async_session.execute(query)
        return [
            Organization(
                pk=row.organization_pk, id=row.organization_id, name=row.organization_name,
                async_session=self._async_session,
            )
            for row in result
        ]
