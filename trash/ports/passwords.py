from abc import ABC, abstractmethod
 
class Passwords(ABC):
    @abstractmethod
    async def set(self, password: str) -> None:
        """Append a new current password."""

    @abstractmethod
    async def verify_version(self, password: str) -> int | None:
        """Return the matching current password version for session issuance."""

    async def verify(self, password: str) -> bool:
        return await self.verify_version(password) is not None
