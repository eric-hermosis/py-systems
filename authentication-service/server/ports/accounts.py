from abc import ABC, abstractmethod
from typing import Protocol
from typing import Optional
from typing import Any
from uuid import UUID

from server.ports.credentials import Credentials
from server.ports.credentials import Usernames, Passwords
from server.ports.sessions import Session, Sessions 

class Account(Protocol):
    id: UUID
    credentials: Credentials
    sessions: Sessions

    async def save(self) -> None: 
        ...

class Accounts(ABC):
    usernames: Usernames
    passwords: Passwords

    @abstractmethod
    async def create(self) -> Account:
        ... 

    @abstractmethod
    async def read(self, **kwargs) -> Optional[Account]:
        ...
          
    @abstractmethod
    async def delete(self, account: Account) -> None:
        ...

