from abc import ABC, abstractmethod


class Passwords(ABC):
    @abstractmethod
    async def update(self, password: str | bytes) -> None:
        """Replace the password and revoke existing sessions on success."""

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