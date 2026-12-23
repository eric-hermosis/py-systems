from abc import ABC, abstractmethod
from typing import Protocol, runtime_checkable
from uuid import UUID

@runtime_checkable
class Session(Protocol):
    id: UUID
    token: bytes | None

class Sessions(ABC):
    @abstractmethod
    async def create(self, *, password_version: int) -> Session | None:
        """Issue a session if the lookup and verified password are still current."""

    @abstractmethod
    async def read(self, id: UUID) -> Session | None: ...

    @abstractmethod
    async def delete(self, session: Session) -> None: ...
