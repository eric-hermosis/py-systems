import builtins
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol
from uuid import UUID


class Member(Protocol):
    id: UUID
    account_id: UUID
    name: str
    email: str
    role: str
    status: str
    joined_at: datetime

    async def assign(self, role: str) -> None: ...

    async def suspend(self) -> None: ...

    async def restore(self) -> None: ...

    async def remove(self) -> None: ...


class Members(ABC):
    """One organization's roster. Mutations are staged under the root lock."""

    @abstractmethod
    async def add(
        self, account_id: UUID, name: str, email: str, role: str, *, joined_at: datetime | None = None
    ) -> Member: ...

    @abstractmethod
    async def active(self, account_id: UUID) -> Member | None:
        """Resolve an active actor in the current organization only."""

    @abstractmethod
    async def list(self) -> builtins.list[Member]:
        """Include removed memberships to preserve history."""
