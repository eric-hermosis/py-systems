from datetime import datetime
from hashlib import sha256
from secrets import token_bytes

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from server.adapters.tables import challenges
from server.ports.challenges import Challenges as ChallengesPort


def _context_hash(context: str) -> bytes:
    return sha256(context.encode("ascii")).digest()


class Challenges(ChallengesPort):
    def __init__(self, sessions: async_sessionmaker[AsyncSession]) -> None:
        self._sessions = sessions

    async def create(self, context: str, expires_at: datetime) -> str:
        fields = challenges.columns
        stale = fields.expires_at <= func.statement_timestamp()
        expired = (
            select(fields.context_hash)
            .where(stale)
            .limit(100)
            .with_for_update(skip_locked=True)
        )
        cleanup = (
            delete(challenges)
            .where(fields.context_hash.in_(expired))
        )
        challenge = token_bytes(32)
        command = (
            insert(challenges)
            .values(context_hash=_context_hash(context), challenge=challenge, expires_at=expires_at)
            .on_conflict_do_update(
                index_elements=[fields.context_hash],
                set_={
                    "challenge": case((stale, challenge), else_=fields.challenge),
                    "expires_at": case((stale, expires_at), else_=fields.expires_at),
                },
            )
            .returning(fields.challenge)
        )
        async with self._sessions.begin() as session:
            await session.execute(cleanup)
            result = await session.execute(command)
            return result.scalar_one().hex()

    async def read(self, context: str) -> str | None:
        query = (
            select(challenges.columns.challenge)
            .where(challenges.columns.context_hash == _context_hash(context))
            .where(challenges.columns.expires_at > func.statement_timestamp())
        )
        async with self._sessions() as session:
            result = await session.execute(query)
            token = result.scalar_one_or_none()
            if token is None:
                return None
            return token.hex()

    async def delete(self, context: str) -> bool:
        command = (
            delete(challenges)
            .where(challenges.columns.context_hash == _context_hash(context))
            .where(challenges.columns.expires_at > func.statement_timestamp())
            .returning(challenges.columns.context_hash)
        )
        async with self._sessions.begin() as session:
            result = await session.execute(command)
            return result.one_or_none() is not None
