from abc import ABC, abstractmethod

class Usernames(ABC):
    ...

class Passwords(ABC):
    ...

    @abstractmethod
    async def retain(self, password: str) -> None:
        """
        OWASP's guidance for reducing authentication timing differences
        states that a dummy password should be checked if not account is found.
        """
        ...

class Credentials(ABC):

    @abstractmethod
    async def add(self, username: str, password: str) -> None:
        """Set the initial credentials or raise Conflict if the username is taken."""

    @abstractmethod
    async def verify(self, username: str, password: str) -> bool:
        """Check the current credentials of this account."""
