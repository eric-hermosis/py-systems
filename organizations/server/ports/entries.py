import builtins
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol
from uuid import UUID


class Entry(Protocol):
    actor: str
    action: str
    subject: str
    created_at: datetime


class Entries(ABC):
    """Append-only activity in the root transaction."""

    @abstractmethod
    async def append(self, actor_id: UUID, actor: str, action: str, subject: str) -> None: ...

    @abstractmethod
    async def list(self) -> builtins.list[Entry]:
        """Return the latest 100 entries, newest first."""
