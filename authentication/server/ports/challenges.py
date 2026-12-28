from abc import ABC, abstractmethod
from datetime import datetime


class Challenges(ABC):
    """Synchronizer tokens bound to a random browser session secret."""

    @abstractmethod
    async def create(self, context: str, expires_at: datetime) -> str:
        """Create a token or return the existing live token for this context."""

    @abstractmethod
    async def read(self, context: str) -> str | None:
        """Return the current token or None for an unknown or expired context."""

    @abstractmethod
    async def delete(self, context: str) -> bool:
        """Invalidate a live challenge. Only the first removal returns True."""
