import builtins
from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from organizations.server.adapters.tables import invitations
from organizations.server.ports import invitations as ports


def pending() -> ColumnElement[bool]:
    fields = invitations.columns
    return and_(
        fields.invitation_revoked_at.is_(None),
        fields.invitation_accepted_at.is_(None),
        fields.invitation_expires_at > func.statement_timestamp(),
    )


def fingerprint(code: str) -> bytes:
    return sha256(code.encode("utf-8")).digest()


class Invitation:
    def __init__(self, id: UUID, name: str, email: str, role: str, expires_at: datetime) -> None:
        self.id = id
        self.name = name
        self.email = email
        self.role = role
        self.expires_at = expires_at


class Invitations(ports.Invitations):
    def __init__(self, organization_pk: int, async_session: AsyncSession) -> None:
        self._organization_pk = organization_pk
        self._async_session = async_session

    async def create(self, name: str, email: str, role: str, days: int) -> str:
        code = token_urlsafe(32)
        command = (
            insert(invitations)
            .values(
                organization_pk=self._organization_pk, invitation_name=name, invitation_email=email,
                invitation_role=role, invitation_hash=fingerprint(code),
                invitation_expires_at=func.statement_timestamp() + timedelta(days=days),
            )
        )
        await self._async_session.execute(command)
        return code

    async def accept(self, code: str) -> ports.Invitation | None:
        fields = invitations.columns
        command = (
            update(invitations)
            .where(fields.organization_pk == self._organization_pk)
            .where(fields.invitation_hash == fingerprint(code))
            .where(pending())
            .values(invitation_accepted_at=func.statement_timestamp())
            .returning(fields.invitation_id, fields.invitation_name, fields.invitation_email,
                       fields.invitation_role, fields.invitation_expires_at)
        )
        result = await self._async_session.execute(command)
        row = result.one_or_none()
        if row is None:
            return None
        return Invitation(
            id=row.invitation_id, name=row.invitation_name, email=row.invitation_email,
            role=row.invitation_role, expires_at=row.invitation_expires_at,
        )

    async def revoke(self, id: UUID) -> bool:
        fields = invitations.columns
        command = (
            update(invitations)
            .where(fields.organization_pk == self._organization_pk)
            .where(fields.invitation_id == id)
            .where(pending())
            .values(invitation_revoked_at=func.statement_timestamp())
            .returning(fields.invitation_id)
        )
        result = await self._async_session.execute(command)
        return result.one_or_none() is not None

    async def list(self) -> builtins.list[ports.Invitation]:
        fields = invitations.columns
        query = (
            select(fields.invitation_id, fields.invitation_name, fields.invitation_email,
                   fields.invitation_role, fields.invitation_expires_at)
            .where(fields.organization_pk == self._organization_pk)
            .where(pending())
            .order_by(fields.invitation_pk.desc())
        )
        result = await self._async_session.execute(query)
        return [
            Invitation(
                id=row.invitation_id, name=row.invitation_name, email=row.invitation_email,
                role=row.invitation_role, expires_at=row.invitation_expires_at,
            )
            for row in result
        ]
