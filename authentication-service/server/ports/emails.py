from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Protocol


class Email(Protocol):
    address: str


class Emails(ABC):

    @abstractmethod
    async def create(self, address: str) -> Email:
        ...

    @abstractmethod
    async def list(self) -> Sequence[Email]:
        ...

    @abstractmethod
    async def delete(self, email: Email) -> None:
        ...
