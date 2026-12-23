from abc import ABC, abstractmethod
from uuid import UUID
from typing import Protocol 
from typing import Optional
from datetime import datetime

class Email(Protocol):
    created_at : datetime
    verified_at: datetime | None

    @property
    def is_verified(self) -> bool:
        ...


class Emails(ABC):
    ...

    async def create(self, address: str) -> Email:
        ...

    async def read(self, address: str) -> Optional[Email]:
        ...

    async def list(self) -> list[Email]:
        ...

    async def delete(self, email: Email) -> None:
        ...