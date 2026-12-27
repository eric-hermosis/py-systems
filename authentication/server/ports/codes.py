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
    async def issue(self, *, purpose: Purpose, binding: str | None = None) -> str:
        """Replace the identifier's previous code and return a code for trusted delivery.

        Codes expire in ten minutes. Verification requires a pending identifier.
        An optional unique, nonempty binding lets the caller find this
        verification later. Sign-in requires a verified identifier and a
        provider that allows sign-in codes. Raise ValueError for an empty
        binding, a binding on a sign-in code or an unavailable identifier.
        """

    @abstractmethod
    async def verify(self, code: str, *, purpose: Purpose, binding: str | None = None) -> bool:
        """Consume a code. Sign-in leaves the verification time unchanged.

        Supply the same binding used at issuance, if any. Return False for
        a different binding or purpose, an invalid, expired, replaced or used
        code, or an unavailable identifier. Five wrong attempts revoke the code.
        """
