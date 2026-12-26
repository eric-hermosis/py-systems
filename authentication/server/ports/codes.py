from abc import ABC, abstractmethod
from enum import StrEnum


class Purpose(StrEnum):
    VERIFICATION = "verification"
    LOGIN = "login"


class Codes(ABC):
    """Single-use codes for one identifier.

    Pass a Purpose member to each operation. Other types raise TypeError.
    """

    @abstractmethod
    async def issue(self, *, purpose: Purpose) -> str:
        """Replace the identifier's previous code and return a code for trusted delivery.

        Codes expire in ten minutes. Verification requires a pending identifier.
        Sign-in requires a verified identifier and a provider that allows
        sign-in codes. Raise ValueError if unavailable.
        """

    @abstractmethod
    async def verify(self, code: str, *, purpose: Purpose) -> bool:
        """Consume a code. Sign-in leaves the verification time unchanged.

        Return False for a different purpose, an invalid, expired, replaced
        or used code, or an unavailable identifier. Five wrong attempts
        revoke the code.
        """
