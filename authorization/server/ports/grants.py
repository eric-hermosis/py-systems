from abc import ABC, abstractmethod
from datetime import datetime
from typing import NamedTuple, Protocol
from uuid import UUID


class InvalidGrant(Exception):
    """The credential or binding is invalid, expired or no longer available."""


class Reused(InvalidGrant):
    """A previously consumed credential matched. Revoke the grant and save."""


class Delegation(NamedTuple):
    """Approved rights. Only the application interprets the opaque context ID."""

    subject: UUID
    organization_id: UUID
    member_id: UUID
    context_id: UUID
    client_id: str
    scopes: frozenset[str]


class Grant(Protocol):
    id: UUID
    delegation: Delegation
    redirect_uri: str
    refreshable: bool
    expires_at: datetime

    async def redeem(self, code: str, challenge: str) -> str | None:
        """Consume a bound code and stage the first optional refresh token.

        Raise InvalidGrant on mismatch or expiry and Reused on repetition.
        """

    async def rotate(self, token: str) -> str:
        """Replace this grant's refresh token or raise InvalidGrant or Reused."""

    async def revoke(self) -> None:
        """Stage invalidation of the entire family, including access tokens."""

    async def save(self) -> None:
        """Commit the grant and its pending credential transitions."""


class Grants(ABC):
    @abstractmethod
    async def create(
        self, delegation: Delegation, *, redirect_uri: str, code: str, challenge: str, refreshable: bool
    ) -> Grant:
        """Stage a new grant with an unredeemed code and fixed expiration."""

    @abstractmethod
    async def read(
        self, *, id: UUID | None = None, code: str | None = None, refresh: str | None = None,
        write: bool = True,
    ) -> Grant | None:
        """Supply one lookup or get TypeError. Return None for missing, revoked or expired grants.

        Credential lookups include spent credentials for reuse detection. ID lookup
        requires a redeemed grant. By default lock the grant for mutation.
        """
