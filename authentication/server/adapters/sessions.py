import builtins
from datetime import datetime
from hashlib import sha256
from secrets import token_bytes
from uuid import UUID

from sqlalchemy import ColumnElement, and_, func, insert, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import accounts, active_sessions_view, sessions
from server.ports import sessions as session_ports
from server.ports.sessions import IDLE_TIMEOUT, LIFETIME


def active_token(token: str) -> ColumnElement[bool] | None:
    if len(token) != 64:
        return None
    try:
        raw = bytes.fromhex(token)
    except ValueError:
        return None
    if raw.hex() != token:
        return None
    return and_(
        active_sessions_view.columns.session_token_hash == sha256(raw).digest(),
        recently_used(),
    )


def recently_used() -> ColumnElement[bool]:
    return active_sessions_view.columns.session_last_used_at > func.statement_timestamp() - IDLE_TIMEOUT


class Session:
    def __init__(
        self,
        id: UUID,
        account_id: UUID,
        created_at: datetime,
        last_used_at: datetime,
        expires_at: datetime,
        token: str | None = None,
    ) -> None:
        self.id = id
        self.account_id = account_id
        self.created_at = created_at
        self.last_used_at = last_used_at
        self.expires_at = expires_at
        self.token = token


class Sessions(session_ports.Sessions):
    def __init__(self, account_pk: int, account_id: UUID, async_session: AsyncSession) -> None:
        self._account_pk = account_pk
        self._account_id = account_id
        self._async_session = async_session

    async def create(self) -> session_ports.Session | None:
        token = token_bytes(32)
        query = (
            select(
                accounts.columns.account_pk,
                literal(sha256(token).digest()),
                func.statement_timestamp() + LIFETIME,
            )
                .where(accounts.columns.account_pk == self._account_pk)
                .where(accounts.columns.account_disabled_at.is_(None))
        )
        command = (
            insert(sessions)
                .from_select(["account_pk", "session_token_hash", "session_expires_at"], query)
                .returning(
                    sessions.columns.session_id,
                    sessions.columns.session_created_at,
                    sessions.columns.session_last_used_at,
                    sessions.columns.session_expires_at,
                )
        )
        result = await self._async_session.execute(command)
        row = result.one_or_none()
        if row is None:
            return None

        return Session(
            id=row.session_id,
            account_id=self._account_id,
            token=token.hex(),
            created_at=row.session_created_at,
            last_used_at=row.session_last_used_at,
            expires_at=row.session_expires_at,
        )

    async def read(self, id: UUID) -> session_ports.Session | None:
        active = active_sessions_view.columns
        query = (
            select(active.session_id, active.session_created_at, active.session_last_used_at, active.session_expires_at)
            .where(active.account_pk == self._account_pk)
            .where(active.session_id == id)
            .where(recently_used())
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None

        return Session(
            id=row.session_id,
            account_id=self._account_id,
            created_at=row.session_created_at,
            last_used_at=row.session_last_used_at,
            expires_at=row.session_expires_at,
        )

    async def resume(self, token: str) -> session_ports.Session | None:
        active = active_token(token)
        if active is None:
            return None

        command = (
            update(sessions)
            .where(sessions.columns.account_pk == self._account_pk)
            .where(sessions.columns.session_pk == active_sessions_view.columns.session_pk)
            .where(active)
            .where(sessions.columns.session_revoked_at.is_(None))
            .values(session_last_used_at=func.greatest(
                sessions.columns.session_last_used_at, func.statement_timestamp()
            ))
            .returning(
                sessions.columns.session_id,
                sessions.columns.session_created_at,
                sessions.columns.session_last_used_at,
                sessions.columns.session_expires_at,
            )
        )
        result = await self._async_session.execute(command)
        row = result.one_or_none()
        if row is None:
            return None

        return Session(
            id=row.session_id,
            account_id=self._account_id,
            created_at=row.session_created_at,
            last_used_at=row.session_last_used_at,
            expires_at=row.session_expires_at,
        )

    async def list(self) -> builtins.list[session_ports.Session]:
        active = active_sessions_view
        query = (
            select(
                active.columns.session_id,
                active.columns.session_created_at,
                active.columns.session_last_used_at,
                active.columns.session_expires_at,
            )
                .where(active.columns.account_pk == self._account_pk)
                .where(recently_used())
                .order_by(active.columns.session_pk)
        )
        result = await self._async_session.execute(query)
        return [
            Session(
                id=row.session_id,
                account_id=self._account_id,
                created_at=row.session_created_at,
                last_used_at=row.session_last_used_at,
                expires_at=row.session_expires_at,
            )
            for row in result
        ]

    async def delete(self, session: session_ports.Session) -> None:
        command = (
            update(sessions)
            .where(sessions.columns.account_pk == self._account_pk)
            .where(sessions.columns.session_id == session.id)
            .where(sessions.columns.session_revoked_at.is_(None))
            .values(session_revoked_at=func.statement_timestamp())
        )
        await self._async_session.execute(command)

    async def revoke_all(self) -> None:
        command = (
            update(sessions)
            .where(sessions.columns.account_pk == self._account_pk)
            .where(sessions.columns.session_revoked_at.is_(None))
            .values(session_revoked_at=func.statement_timestamp())
        )
        await self._async_session.execute(command)
