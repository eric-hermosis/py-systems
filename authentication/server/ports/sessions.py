import builtins
from abc import ABC, abstractmethod
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

LIFETIME = timedelta(hours=8)
IDLE_TIMEOUT = timedelta(minutes=30)


class Session(Protocol):
    """An account session. Only creation returns the bearer token."""

    id: UUID
    account_id: UUID
    token: str | None
    created_at: datetime
    last_used_at: datetime
    expires_at: datetime


class Sessions(ABC):
    """Sessions belonging to one account."""

    @abstractmethod
    async def create(self) -> Session | None:
        """Create a session after authentication. Return None for an unavailable account."""

    @abstractmethod
    async def read(self, id: UUID) -> Session | None:
        """Find an active session by management ID within this account only.

        Return None for foreign or unavailable sessions. Leave activity unchanged.
        """

    @abstractmethod
    async def resume(self, token: str) -> Session | None:
        """Record activity and return the session without its bearer token.

        Return None for a foreign, unknown, malformed, revoked, idle or expired
        token or a disabled account. Recheck eligibility even after a lookup.
        """

    @abstractmethod
    async def list(self) -> builtins.list[Session]:
        """Return active sessions in creation order without tokens or activity updates."""

    @abstractmethod
    async def delete(self, session: Session) -> None:
        """Remove this account's session. Ignore missing or foreign sessions."""

    @abstractmethod
    async def revoke_all(self) -> None:
        """Stage revocation for every remaining session of this account."""
