from abc import ABC, abstractmethod
from uuid import UUID

from server.ports.codes import Codes
from server.ports.emails import Email
from server.ports.phones import Phone


class Registrations(ABC):
    """Pending enrollments bound to a server-recognized client."""

    @abstractmethod
    async def create(self, contact: Email | Phone, *, client: str) -> str:
        """Bind the contact's open verification code to an opaque handle.

        Use immediately after issuing the code in the same transaction.
        Raise ValueError if the client is empty or no verification is open.
        """

    @abstractmethod
    async def read(self, handle: str, *, client: str) -> tuple[UUID, Codes] | None:
        """Return the account ID and codes for the original verification.

        Return None for a mismatched client, unknown handle, or verification
        that was used, replaced, revoked, deleted or expired.
        """
