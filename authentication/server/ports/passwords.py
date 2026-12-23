from abc import ABC, abstractmethod
from uuid import UUID
from typing import Protocol 
from typing import Optional

class Passwords(ABC):
    ...

    @abstractmethod
    async def update(self, password: str | bytes) -> bool:
        """
        Updates the current password of an account.
        """

    @abstractmethod
    async def verify(self, password: str | bytes) -> bool:
        """
        Verifies the password of an account.
        """

    @abstractmethod
    async def retain(self, password: str | bytes) -> bool:
        """
        Verifies a dummy password to avoid timing attacks.
        """