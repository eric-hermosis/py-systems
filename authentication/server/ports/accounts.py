from abc import ABC, abstractmethod
from uuid import UUID
from typing import Protocol 
from typing import Optional
from server.ports.emails import Emails
from server.ports.passwords import Passwords

class Account(Protocol):
    """
    An account represents a persistent identity within the authentication
    system to which identifiers, credentials, and sessions may be associated.

    It serves as the aggregate root, encapsulating the business rules and
    enforcing the invariants that govern its lifecycle.
    """
    id: UUID
    emails: Emails
    passwords: Passwords

    async def update(self, username: str) -> None:
        """
        Updates the username of the account.
        """

    async def save(self) -> None:
        """
        Updates the entire aggregate in a single transaction.
        """

class Accounts(ABC):
    """
    A collection of accounts that serves as the repository for the
    authentication bounded context.

    It provides a collection-like interface for accessing and persisting
    account aggregates, abstracting away the underlying storage mechanism.
    """

    @abstractmethod
    async def create(self) -> Account:
        """
        Creates an account entry in the database.
        """

    @abstractmethod
    async def read(self, **kwargs) -> Optional[Account]: 
        """
        Find one account by passing a single key-value pair as keyword arguments. 
        Supported lookups are id=UUID, username=str (current), email=str
        (verified). Login lookups exclude
        disabled accounts. Return None for no match. Raise TypeError for
        missing, multiple, unsupported or incorrectly typed arguments.
        """

    @abstractmethod
    async def delete(self, account: Account) -> None:
        """
        Removes an account from the database.        
        """
