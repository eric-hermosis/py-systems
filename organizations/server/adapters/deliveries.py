from asyncio import to_thread
from pathlib import Path

from organizations.server.ports import deliveries as ports


class Deliveries(ports.Deliveries):
    """Synthetic mailbox for the local launcher. There is no SMTP connection."""

    def __init__(self, inbox: Path) -> None:
        self._inbox = inbox

    def _append(self, email: str, code: str) -> None:
        with self._inbox.open("a", encoding="utf-8") as outbox:
            outbox.write(f"To {email} — invitation code {code}\n")

    async def send(self, email: str, code: str) -> None:
        await to_thread(self._append, email, code)
