from abc import ABC, abstractmethod 

class Usernames(ABC):
    @abstractmethod
    async def set(self, username: str) -> None:
        """Set the current username, retiring any previous username."""
