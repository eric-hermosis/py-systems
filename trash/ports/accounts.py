from abc import ABC, abstractmethod
from typing import Protocol
from uuid import UUID

from server.ports.cryptography import Cryptography
from server.ports.emails import Emails
from server.ports.passwords import Passwords
from server.ports.sessions import Sessions
from server.ports.usernames import Usernames


class Account(Protocol):
    id: UUID
    usernames: Usernames
    passwords: Passwords
    emails: Emails 
    sessions: Sessions

    async def save(self) -> None: ...

class Accounts(ABC):
    password_hasher: Cryptography

    @abstractmethod
    async def create(self) -> Account: ...

    @abstractmethod
    async def read(self, **kwargs: object) -> Account | None:
        """Find one account by passing a single key-value pair as keyword arguments.

        Supported lookups are id=UUID, username=str (current), email=str
        (verified), and session=Session (active). Login lookups exclude
        disabled accounts. Return None for no match. Raise TypeError for
        missing, multiple, unsupported or incorrectly typed arguments.
        """

    @abstractmethod
    async def delete(self, account: Account) -> None: ...
