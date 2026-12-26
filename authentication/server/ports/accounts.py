from abc import ABC, abstractmethod
from typing import Protocol
from uuid import UUID

from server.ports.emails import Emails
from server.ports.passwords import Passwords
from server.ports.phones import Phones
from server.ports.registrations import Registrations
from server.ports.sessions import Session, Sessions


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
    phones: Phones
    sessions: Sessions

    async def is_verified(self) -> bool:
        """Return whether at least one current email or phone is verified."""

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

    dummy_passwords: Passwords
    registrations: Registrations

    @abstractmethod
    async def create(self) -> Account:
        """
        Creates an account entry in the database.
        """

    @abstractmethod
    async def read(self, *args: UUID, **lookup: UUID | str) -> Account | None:
        """
        Find one account by UUID or by a single keyword argument.
        Supported lookups are id=UUID, username=str (current),
        email=str, phone=str or an application-configured password lookup
        (verified). Login lookups exclude disabled providers and accounts and
        keep the matched account and identifier stable until the transaction
        ends. Return None for no match. Raise TypeError for missing, multiple,
        unsupported or incorrectly typed arguments and ValueError for invalid
        identifier syntax.
        """

    @abstractmethod
    async def resume(self, token: str) -> tuple[Account, Session] | None:
        """Look up an active session by token and record its use.

        Return the account and session without its token, or None for an
        unknown, revoked, idle or expired session or a disabled account.
        """

    @abstractmethod
    async def delete(self, account: Account) -> None:
        """
        Removes an account from the database.        
        """
