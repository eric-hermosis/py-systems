from os import getenv
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.ext.asyncio import AsyncEngine

from application import oauth
from application.bootstrap import DEMO_PASSWORD
from application.controllers import router
from application.graph import DEPENDENCIES, build_order
from application.http import conflict, denied, redirect_loopback
from authorization.server.settings import Settings as AuthorizationSettings
from organizations.server.ports.organizations import Conflict, Denied
from server.entrypoint import create_app as authentication_app
from server.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "web" / "dist"


def create_app(
    settings: Settings | None = None, *, engine: AsyncEngine | None = None, inbox: Path = ROOT / ".local/inbox",
    authorization: AuthorizationSettings | None = None,
) -> FastAPI:
    build_order(DEPENDENCIES)
    app = authentication_app(settings, engine=engine)
    app.state.inbox = inbox
    app.state.workspace = True
    if getenv("HERMOSYS_LOCAL_DEMO") == "1":
        app.state.demo_password = DEMO_PASSWORD
        app.middleware("http")(redirect_loopback)
    app.include_router(router)
    oauth.install(app, authorization or AuthorizationSettings())
    app.add_exception_handler(Conflict, conflict)
    app.add_exception_handler(Denied, denied)
    app.mount("/assets", StaticFiles(directory=DIST / "assets", check_dir=False), name="assets")

    @app.get("/", include_in_schema=False)
    async def home() -> RedirectResponse:
        return RedirectResponse("/app", status_code=303)

    @app.get("/app", include_in_schema=False)
    @app.get("/app/{path:path}", include_in_schema=False)
    async def shell() -> FileResponse:
        return FileResponse(
            DIST / "index.html",
            headers={"Content-Security-Policy": (
                "default-src 'none'; style-src 'self'; script-src 'self'; connect-src 'self'; "
                "font-src 'self'; img-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
            )},
        )

    return app


api = create_app()
