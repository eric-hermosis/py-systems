import builtins
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol
from uuid import UUID


class Invitation(Protocol):
    id: UUID
    name: str
    email: str
    role: str
    expires_at: datetime


class Invitations(ABC):
    """Only unexpired, unclaimed and unrevoked invitations are pending."""

    @abstractmethod
    async def create(self, name: str, email: str, role: str, days: int) -> str:
        """Stage an invitation and return the single-use secret for private delivery."""

    @abstractmethod
    async def accept(self, code: str) -> Invitation | None:
        """Consume a pending code. A miss stages nothing."""

    @abstractmethod
    async def revoke(self, id: UUID) -> bool:
        """Return False if the invitation is no longer pending or belongs elsewhere."""

    @abstractmethod
    async def list(self) -> builtins.list[Invitation]: ...
