import builtins
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Protocol

from server.ports.codes import Codes


class Email(Protocol):
    address: str
    created_at: datetime
    codes: Codes

    @property
    def verified_at(self) -> datetime | None:
        ...

    @property
    def is_verified(self) -> bool:
        ...


class Emails(ABC):
    """Email addresses belonging to one account."""

    @abstractmethod
    async def create(self, address: str) -> Email:
        """Add a pending address. Raise ValueError for invalid syntax."""

    @abstractmethod
    async def read(self, address: str) -> Email | None:
        """Look up a normalized address or return None. Invalid syntax raises ValueError."""

    @abstractmethod
    async def list(self) -> builtins.list[Email]:
        """Return the account's addresses in insertion order."""

    @abstractmethod
    async def delete(self, email: Email) -> None:
        """Remove this account's email. Ignore foreign, stale or unknown handles."""
