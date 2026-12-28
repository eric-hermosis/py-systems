"""Start a disposable server for Playwright. Launch through ./dev e2e."""
import asyncio
import signal
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

from application.testing import ROOT, test_engine
from application.bootstrap import seed
from application.entrypoint import create_app
from authorization.server.settings import Registration, Settings as AuthorizationSettings
from server.settings import API, Settings


async def run() -> None:
    settings = Settings(api=API(origin="https://localhost:8100"))
    async with test_engine() as engine:
        await seed(engine, settings)
        with TemporaryDirectory(dir=ROOT / ".local") as temporary:
            inbox = Path(temporary) / "inbox"
            authorization = AuthorizationSettings(clients=(
                Registration(
                    id="reports", name="Reports", redirect_uri="https://127.0.0.1:8101/callback",
                    scopes=frozenset({"members.read"}),
                ),
            ))
            app = create_app(settings, engine=engine, inbox=inbox, authorization=authorization)
            pointer = ROOT / ".local/browser-inbox"
            pointer.write_text(str(inbox))
            try:
                config = uvicorn.Config(
                    app, host="127.0.0.1", port=8100, access_log=False, proxy_headers=False,
                    ssl_certfile=str(ROOT / ".local/cert.pem"), ssl_keyfile=str(ROOT / ".local/key.pem"),
                )
                # Uvicorn replays the shutdown signal after its lifespan has stopped.
                # Don't let that second SIGINT cancel the fixture's asynchronous teardown.
                previous = signal.signal(signal.SIGINT, signal.SIG_IGN)
                try:
                    await uvicorn.Server(config).serve()
                finally:
                    signal.signal(signal.SIGINT, previous)
            finally:
                pointer.unlink(missing_ok=True)


if __name__ == "__main__":
    asyncio.run(run())
