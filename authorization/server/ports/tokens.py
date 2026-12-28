from abc import ABC, abstractmethod
from typing import NamedTuple
from uuid import UUID


class InvalidToken(Exception):
    """No valid access token for this resource server."""


class InsufficientScope(Exception):
    """An active delegation does not cover the requested action."""


class WrongOrganization(Exception):
    """The requested organization lies outside this grant."""


class Claims(NamedTuple):
    grant_id: UUID
    subject: UUID
    organization_id: UUID
    client_id: str
    scopes: frozenset[str]


class Tokens(ABC):
    @abstractmethod
    def issue(self, claims: Claims, *, issued_at: int, expires_at: int) -> str:
        """Issue a signed, audience-bound access token with a fresh token ID."""

    @abstractmethod
    def verify(self, token: str) -> Claims:
        """Validate signature, type, issuer, audience, times and claims or raise InvalidToken."""
