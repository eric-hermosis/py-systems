from dataclasses import dataclass, field
from datetime import timedelta
from hashlib import sha256
from secrets import token_bytes
from uuid import UUID

from sqlalchemy import ColumnElement, func, insert, literal, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import accounts, active_sessions_view, current_password_view, sessions
from server.ports.sessions import Session as SessionPort, Sessions as SessionsPort


@dataclass
class Session:
    id: UUID
    token: bytes | None = field(default=None, repr=False)


class Sessions(SessionsPort):
    def __init__(self, account_pk: int, session: AsyncSession, lookup: ColumnElement[bool]) -> None:
        self._pk = account_pk
        self._session = session
        self._lookup = lookup

    async def create(self, *, password_version: int) -> Session | None:
        token = token_bytes(32) 
        eligible = (
            select(
                accounts.columns.account_pk,
                current_password_view.columns.password_version,
                literal(sha256(token).digest()),
                func.statement_timestamp() + timedelta(hours=24),
            )
            .join(current_password_view, accounts.columns.account_pk == current_password_view.columns.account_pk)
            .where(
                accounts.columns.account_pk == self._pk,
                accounts.columns.account_disabled_at.is_(None),
                current_password_view.columns.password_version == password_version,
                self._lookup,
            )
        )
        command = (
            insert(sessions)
            .from_select(
                ["account_pk", "password_version", "session_token_hash", "session_expires_at"],
                eligible,
            )
            .returning(sessions.columns.session_id)
        )
        session_id = await self._session.scalar(command)
        return Session(session_id, token) if session_id is not None else None

    async def read(self, id: UUID) -> Session | None:
        session_id = await self._session.scalar(
            select(active_sessions_view.columns.session_id).where(
                active_sessions_view.columns.account_pk == self._pk,
                active_sessions_view.columns.session_id == id,
            )
        )
        return Session(session_id) if session_id is not None else None

    async def delete(self, session: SessionPort) -> None:
        await self._session.execute(
            update(sessions)
            .where(
                sessions.columns.account_pk == self._pk,
                sessions.columns.session_id == session.id,
                sessions.columns.session_revoked_at.is_(None),
            )
            .values(session_revoked_at=func.statement_timestamp())
        )
