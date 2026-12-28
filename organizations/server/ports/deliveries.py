from abc import ABC, abstractmethod


class Deliveries(ABC):
    """Private channel for an already committed invitation."""

    @abstractmethod
    async def send(self, email: str, code: str) -> None:
        """Deliver only to the intended recipient. Never log the invitation secret."""
