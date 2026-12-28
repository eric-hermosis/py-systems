from abc import ABC, abstractmethod
from typing import Protocol


SCOPES: dict[str, str] = {
    "members.read": "Read the active directory, including names, roles and email addresses.",
    "activity.read": "Read the activity log, including actors and subjects of changes.",
}


class Client(Protocol):
    id: str
    name: str
    redirect_uri: str
    scopes: frozenset[str]
    refreshable: bool


class Clients(ABC):
    """Trusted public client registrations. Registration is operator-only."""

    @abstractmethod
    def read(self, id: str) -> Client | None:
        """Return the exact registration or None for an unknown client ID."""
