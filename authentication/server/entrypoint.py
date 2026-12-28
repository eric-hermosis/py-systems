from asyncio import Semaphore
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from server.adapters.challenges import Challenges
from server.adapters.limits import Limits
from server.adapters.passwords import Blocklist
from server.controllers import authentication, registration
from server.controllers.errors import install_handlers
from server.controllers.security import secure_requests
from server.settings import SERVER, Settings


def create_app(settings: Settings | None = None, *, engine: AsyncEngine | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        config = settings or Settings()
        database = engine or create_async_engine(config.database.url, hide_parameters=True)
        try:
            sessions = async_sessionmaker(database, expire_on_commit=False)
            app.state.settings = config
            app.state.sessions = sessions
            app.state.limits = Limits(sessions, config.cryptography, config.limits)
            app.state.challenges = Challenges(sessions)
            app.state.password_slots = Semaphore(config.api.password_workers)
            app.state.blocklist = Blocklist(config.password_blocklist) if config.password_blocklist else ()
            yield
        finally:
            if engine is None:
                await database.dispose()

    app = FastAPI(lifespan=lifespan, redirect_slashes=False, openapi_url=None)
    app.middleware("http")(secure_requests)
    install_handlers(app)
    app.mount("/static", StaticFiles(directory=SERVER / "static"), name="static")
    app.include_router(authentication.router)
    app.include_router(registration.router)
    return app


api = create_app()
