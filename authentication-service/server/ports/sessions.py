from abc import ABC, abstractmethod
from typing import Protocol
from uuid import UUID


class Session(Protocol):
    id: UUID


class Sessions(ABC):

    @abstractmethod
    async def create(self) -> Session:
        ...

    @abstractmethod
    async def read(self, id: UUID) -> Session | None:
        ...

    @abstractmethod
    async def delete(self, session: Session) -> None:
        ...
