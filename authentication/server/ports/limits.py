from abc import ABC, abstractmethod
from enum import StrEnum


class Action(StrEnum):
    CLIENT = "client"
    LOGIN = "login"
    REGISTRATION = "registration"


class RateLimited(Exception):
    def __init__(self, retry_after: int) -> None:
        super().__init__("Too many attempts")
        self.retry_after = retry_after


class Limits(ABC):
    @abstractmethod
    async def check(self, action: Action, subject: str) -> None:
        """Charge one attempt for a client address or exact username.

        Raise RateLimited with seconds to wait if the window is full.
        Attempts survive a failed or rolled-back account transaction.
        """
