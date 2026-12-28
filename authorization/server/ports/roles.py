from abc import ABC, abstractmethod
from typing import Protocol


class Role(Protocol):
    name: str
    permissions: frozenset[str]

    def allows(self, action: str) -> bool: ...


class Roles(ABC):
    """Read-only policy catalog. Unknown roles and actions grant nothing."""

    @abstractmethod
    def list(self) -> tuple[Role, ...]: ...
