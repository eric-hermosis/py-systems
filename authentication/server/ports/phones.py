import builtins
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol

from server.ports.codes import Codes


class Phone(Protocol):
    number: str
    created_at: datetime
    codes: Codes

    @property
    def verified_at(self) -> datetime | None:
        ...

    @property
    def is_verified(self) -> bool:
        ...


class Phones(ABC):
    """International phone numbers belonging to one account."""

    @abstractmethod
    async def create(self, number: str) -> Phone:
        """Add a pending number with a + country code. Invalid numbers raise ValueError."""

    @abstractmethod
    async def read(self, number: str) -> Phone | None:
        """Look up an international number or return None. Invalid numbers raise ValueError."""

    @abstractmethod
    async def list(self) -> builtins.list[Phone]:
        """Return this account's numbers in insertion order."""

    @abstractmethod
    async def delete(self, phone: Phone) -> None:
        """Remove this account's phone and codes. Ignore foreign, stale or unknown handles."""
