import builtins
from abc import ABC, abstractmethod
from typing import Protocol
from uuid import UUID

from organizations.server.ports.entries import Entries
from organizations.server.ports.invitations import Invitations
from organizations.server.ports.members import Member, Members


class Denied(Exception):
    """No active membership with the required permission."""


class Conflict(Exception):
    """The requested change cannot be applied to the current state."""


class Organization(Protocol):
    id: UUID
    name: str
    members: Members
    invitations: Invitations
    entries: Entries

    async def rename(self, name: str) -> None: ...

    async def transfer(self, owner: Member, successor: Member) -> None:
        """Swap the active owner under the organization lock, leaving one owner."""

    async def save(self) -> None: ...


class Organizations(ABC):
    """Use a locked root for every mutation and a shared lock for consistent reads."""

    @abstractmethod
    async def create(self, name: str) -> Organization: ...

    @abstractmethod
    async def read(self, id: UUID, *, write: bool = False) -> Organization | None: ...

    @abstractmethod
    async def invited(self, code: str) -> Organization | None:
        """Find and lock the owning root. Recheck invitation validity on consumption."""

    @abstractmethod
    async def list(self, account_id: UUID) -> builtins.list[Organization]:
        """Only organizations where this account is active."""
