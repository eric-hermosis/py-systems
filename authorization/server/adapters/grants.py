from datetime import datetime, timedelta
from hashlib import sha256
from secrets import token_urlsafe
from uuid import UUID, uuid4

from sqlalchemy import ColumnElement, and_, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from authorization.server.adapters.tables import grants, refresh_tokens
from authorization.server.ports import grants as grant_ports
from authorization.server.ports.grants import Delegation, InvalidGrant, Reused


def fingerprint(value: str) -> bytes:
    return sha256(value.encode()).digest()


def active() -> ColumnElement[bool]:
    return and_(
        grants.columns.grant_revoked_at.is_(None),
        grants.columns.grant_expires_at > func.statement_timestamp(),
    )


class Grant:
    def __init__(
        self, *, pk: int, id: UUID, subject: UUID, organization_id: UUID, member_id: UUID,
        context_id: UUID, client_id: str, scope: str, redirect_uri: str, refreshable: bool,
        expires_at: datetime, async_session: AsyncSession,
    ) -> None:
        self._pk = pk
        self._async_session = async_session
        self.id: UUID = id
        self.delegation: Delegation = Delegation(
            subject=subject, organization_id=organization_id, member_id=member_id,
            context_id=context_id, client_id=client_id, scopes=frozenset(scope.split()),
        )
        self.redirect_uri: str = redirect_uri
        self.refreshable: bool = refreshable
        self.expires_at: datetime = expires_at

    async def _issue_refresh(self) -> str:
        token = token_urlsafe(32)
        command = (
            insert(refresh_tokens)
            .values(grant_pk=self._pk, refresh_token_hash=fingerprint(token))
        )
        await self._async_session.execute(command)
        return token

    async def redeem(self, code: str, challenge: str) -> str | None:
        fields = grants.columns
        matches = and_(
            fields.grant_pk == self._pk, fields.code_hash == fingerprint(code),
            fields.code_challenge == challenge, active(),
        )
        command = (
            update(grants)
            .where(matches)
            .where(fields.code_expires_at > func.statement_timestamp())
            .where(fields.code_used_at.is_(None))
            .values(code_used_at=func.statement_timestamp())
            .returning(fields.grant_pk)
        )
        result = await self._async_session.execute(command)
        if result.one_or_none() is None:
            query = (
                select(fields.grant_pk)
                .where(matches)
                .where(fields.code_used_at.is_not(None))
            )
            result = await self._async_session.execute(query)
            if result.one_or_none() is not None:
                raise Reused
            raise InvalidGrant
        if self.refreshable:
            return await self._issue_refresh()
        return None

    async def rotate(self, token: str) -> str:
        fields = refresh_tokens.columns
        matches = and_(fields.grant_pk == self._pk, fields.refresh_token_hash == fingerprint(token))
        command = (
            update(refresh_tokens)
            .where(matches)
            .where(fields.grant_pk == grants.columns.grant_pk)
            .where(active())
            .where(fields.refresh_token_used_at.is_(None))
            .values(refresh_token_used_at=func.statement_timestamp())
            .returning(fields.grant_pk)
        )
        result = await self._async_session.execute(command)
        if result.one_or_none() is None:
            query = (
                select(fields.grant_pk)
                .where(matches)
                .where(fields.refresh_token_used_at.is_not(None))
            )
            result = await self._async_session.execute(query)
            if result.one_or_none() is not None:
                raise Reused
            raise InvalidGrant
        return await self._issue_refresh()

    async def revoke(self) -> None:
        command = (
            update(grants)
            .where(grants.columns.grant_pk == self._pk)
            .where(grants.columns.grant_revoked_at.is_(None))
            .values(grant_revoked_at=func.statement_timestamp())
        )
        await self._async_session.execute(command)

    async def save(self) -> None:
        await self._async_session.commit()


class Grants(grant_ports.Grants):
    def __init__(self, async_session: AsyncSession) -> None:
        self._async_session = async_session

    async def create(
        self, delegation: Delegation, *, redirect_uri: str, code: str, challenge: str, refreshable: bool
    ) -> grant_ports.Grant:
        command = (
            insert(grants)
            .values(
                grant_id=uuid4(), account_id=delegation.subject, organization_id=delegation.organization_id,
                member_id=delegation.member_id, context_id=delegation.context_id, client_id=delegation.client_id,
                grant_scope=" ".join(sorted(delegation.scopes)), grant_redirect_uri=redirect_uri,
                grant_refreshable=refreshable, grant_expires_at=func.statement_timestamp() + timedelta(hours=1),
                code_hash=fingerprint(code), code_challenge=challenge,
                code_expires_at=func.statement_timestamp() + timedelta(seconds=60),
            )
            .returning(grants)
        )
        result = await self._async_session.execute(command)
        row = result.one()
        return Grant(
            pk=row.grant_pk, id=row.grant_id, subject=row.account_id, organization_id=row.organization_id,
            member_id=row.member_id, context_id=row.context_id, client_id=row.client_id, scope=row.grant_scope,
            redirect_uri=row.grant_redirect_uri, refreshable=row.grant_refreshable,
            expires_at=row.grant_expires_at, async_session=self._async_session,
        )

    async def read(
        self, *, id: UUID | None = None, code: str | None = None, refresh: str | None = None,
        write: bool = True,
    ) -> grant_ports.Grant | None:
        if sum(item is not None for item in (id, code, refresh)) != 1:
            raise TypeError("Provide exactly one grant lookup")
        fields = grants.columns
        if code is not None:
            match = fields.code_hash == fingerprint(code)
        elif refresh is not None:
            owner = (
                select(refresh_tokens.columns.grant_pk)
                .where(refresh_tokens.columns.refresh_token_hash == fingerprint(refresh))
                .scalar_subquery()
            )
            match = fields.grant_pk == owner
        else:
            match = and_(fields.grant_id == id, fields.code_used_at.is_not(None))

        query = (
            select(grants)
            .where(match)
            .where(active())
        )
        if write:
            query = query.with_for_update()
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None
        return Grant(
            pk=row.grant_pk, id=row.grant_id, subject=row.account_id, organization_id=row.organization_id,
            member_id=row.member_id, context_id=row.context_id, client_id=row.client_id, scope=row.grant_scope,
            redirect_uri=row.grant_redirect_uri, refreshable=row.grant_refreshable,
            expires_at=row.grant_expires_at, async_session=self._async_session,
        )
