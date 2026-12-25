from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional, Protocol


class Email(Protocol):
    address: str
    created_at: datetime
    verified_at: datetime | None

    @property
    def is_verified(self) -> bool:
        ...


class Emails(ABC):
    """Email addresses belonging to one account."""

    @abstractmethod
    async def create(self, address: str) -> Email:
        """Add a pending address. Raise ValueError for invalid syntax."""

    @abstractmethod
    async def read(self, address: str) -> Optional[Email]:
        """Look up a normalized address or return None. Invalid syntax raises ValueError."""

    @abstractmethod
    async def list(self) -> list[Email]:
        """Return the account's addresses in insertion order."""

    @abstractmethod
    async def delete(self, email: Email) -> None:
        """Remove the email only if it belongs to this account."""
