from datetime import timedelta
from hmac import digest

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from server.adapters.tables import limits
from server.ports.limits import Action, Limits as LimitsPort, RateLimited
from server.settings import Cryptography, RateLimits


class Limits(LimitsPort):
    def __init__(
        self, sessions: async_sessionmaker[AsyncSession], keys: Cryptography, policy: RateLimits
    ) -> None:
        self._sessions = sessions
        # Separate the limiter's key from every possible UTF-8 username input.
        self._key = digest(keys.username_hmac_key.get_secret_value(), b"\xfflimits", "sha256")
        self._window = timedelta(seconds=policy.window_seconds)
        self._budgets = {
            Action.CLIENT: policy.client,
            Action.LOGIN: policy.login,
            Action.REGISTRATION: policy.registration,
        }

    async def check(self, action: Action, subject: str) -> None:
        key = digest(self._key, f"{action.value}:{subject}".encode("utf-8"), "sha256")
        budget = self._budgets[action]
        fields = limits.columns
        now = func.statement_timestamp()
        expired = fields.expires_at <= now
        command = (
            insert(limits)
            .values(subject_hmac=key, attempts=1, expires_at=now + self._window)
            .on_conflict_do_update(
                index_elements=[fields.subject_hmac],
                set_={
                    "attempts": case((expired, 1), else_=func.least(fields.attempts + 1, budget + 1)),
                    "expires_at": case((expired, now + self._window), else_=fields.expires_at),
                },
            )
            .returning(fields.attempts, func.ceil(func.extract("epoch", fields.expires_at - now)))
        )
        async with self._sessions.begin() as session:
            result = await session.execute(command)
            attempts, remaining = result.one()
            if attempts == 1:
                expired_keys = (
                    select(fields.subject_hmac)
                    .where(expired)
                    .limit(100)
                    .with_for_update(skip_locked=True)
                )
                cleanup = (
                    delete(limits)
                    .where(fields.subject_hmac.in_(expired_keys))
                )
                await session.execute(cleanup)

        if attempts > budget:
            raise RateLimited(max(1, int(remaining)))
