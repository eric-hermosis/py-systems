from abc import ABC, abstractmethod
from typing import Protocol
from uuid import UUID

from server.ports.emails import Emails
from server.ports.passwords import Passwords
from server.ports.phones import Phones
from server.ports.sessions import Sessions


class UsernameTaken(Exception):
    """The username already has a current owner."""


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

    async def verify(self, code: str, *, binding: str) -> bool:
        """Verify the pending email or phone bound to this code on this account.

        Return False for an incorrect code, a foreign or stale binding, or
        a lost ownership claim. Save rejected attempts as well as successes.
        """

    async def update(self, username: str) -> None:
        """
        Update the username. Raise UsernameTaken if another account owns it.
        """

    async def disable(self) -> None:
        """Stage a global sign-in block and revoke every session in this transaction."""

    async def enable(self) -> None:
        """Allow new sign-ins without reviving revoked sessions."""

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
    async def read(self, *args: UUID, **lookup: UUID | str) -> Account | None:
        """
        Find one account by UUID or by a single keyword argument.
        id=UUID includes disabled accounts. session=str finds the owner of
        an active bearer token without recording activity. verification=str
        finds the owner of an open contact binding without consuming it.
        Both require an enabled account.

        Login identifiers are a current username, verified email or phone,
        or a configured password lookup, all strings. These lookups exclude
        disabled providers and accounts and keep the match stable until the
        transaction ends. Return None for no match. Raise TypeError for missing,
        multiple, unsupported or incorrectly typed arguments and ValueError for
        invalid login identifier syntax.
        """

    @abstractmethod
    async def for_password(self, **identifier: str) -> Account:
        """Find a candidate by one login identifier with the same locks as read.

        A miss or malformed value returns a disabled account whose passwords
        always fail verification. Only use the account after checking the
        password. Raise TypeError for unsupported identifiers or combinations.
        """

    @abstractmethod
    async def delete(self, account: Account) -> None:
        """
        Removes an account from the database.        
        """
