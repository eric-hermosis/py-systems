from collections.abc import AsyncIterator
from pathlib import Path
from uuid import uuid4

from httpx import ASGITransport, AsyncClient
from pytest import MonkeyPatch
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from application.bootstrap import register
from application.entrypoint import create_app
from authorization.public import Access
from authorization.server.adapters.roles import Roles
from organizations.server.adapters.organizations import Organizations
from organizations.server.services.administration import Administration
from server.adapters.accounts import Accounts
from server.settings import API, Settings


async def test_demo_bind_address(engine: AsyncEngine, monkeypatch: MonkeyPatch) -> None:
    settings = Settings(api=API(origin="https://localhost:8000"))
    address = "https://127.0.0.1:8000"
    monkeypatch.setenv("HERMOSYS_LOCAL_DEMO", "1")
    app = create_app(settings, engine=engine)
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url=address,
    ) as client:
        for path in ("/", "/sign-in", "/sign-up", "/account", "/app", "/app/example/members?page=2"):
            response = await client.get(path)
            assert response.status_code == 307
            assert response.headers["location"] == settings.api.public_origin + path
            assert "set-cookie" not in response.headers
        assert (await client.get("/sign-in", follow_redirects=True)).status_code == 200
        assert (await client.post("/sign-in")).status_code == 400
        assert (await client.get("/api/organizations")).status_code == 400
        assert (await client.get("/", headers={"Host": "example.com:8000"})).status_code == 400
        assert (await client.get("http://127.0.0.1:8000/")).status_code == 400

    monkeypatch.delenv("HERMOSYS_LOCAL_DEMO")
    app = create_app(settings, engine=engine)
    async with app.router.lifespan_context(app), AsyncClient(transport=ASGITransport(app=app)) as client:
        assert (await client.get(address + "/")).status_code == 400


async def test_json_contract(engine: AsyncEngine, tmp_path: Path) -> None:
    settings = Settings(api=API(origin="https://test.local"))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as session:
        owner = await register(session, settings, uuid4().hex)
        account = await Accounts(settings.cryptography, session).read(id=owner)
        assert account is not None
        issued = await account.sessions.create()
        assert issued and issued.token
        await account.save()
    async with sessions() as session:
        admin = Administration(Organizations(session), Access(Roles()))
        id = await admin.create("Local", owner, "Owner", "owner@example.org")

    app = create_app(settings, engine=engine, inbox=tmp_path / "inbox")
    base = f"/api/organizations/{id}"
    origin = settings.api.public_origin
    async with app.router.lifespan_context(app), AsyncClient(
        transport=ASGITransport(app=app), base_url=origin, headers={"Origin": origin},
    ) as client:
        assert (await client.get(base)).status_code == 401
        client.cookies.set(API.session_cookie, issued.token)
        profile = await client.get("/account", headers={"Accept": "application/json"})
        csrf = profile.headers["x-csrf-token"]
        headers = {"X-CSRF-Token": csrf}
        assert "script-src" not in (await client.get("/account")).headers["Content-Security-Policy"]
        assert (await client.get("/api/unknown")).status_code == 404
        assert (await client.get(f"/api/organizations/{uuid4()}")).status_code == 403
        values = {"name": "New"}
        assert (await client.post(base, json=values)).status_code == 403
        assert (await client.post(base, json=values, headers=list(headers.items()) * 2)).status_code == 403
        assert (await client.post(base, json=values, headers={**headers, "Origin": "https://elsewhere"})).status_code == 403
        assert (await client.post(base, json={**values, "actor": str(owner)}, headers=headers)).status_code == 422
        assert (await client.post(base, data=values, headers=headers)).status_code == 415

        async def chunks() -> AsyncIterator[bytes]:
            yield b"{" + b"x" * settings.api.max_body_bytes
            yield b"}"

        streamed = await client.post(base, content=chunks(), headers={**headers, "Content-Type": "application/json"})
        assert streamed.status_code == 413
        assert (await client.get(base)).json()["name"] == "Local"
        assert (await client.post(base, json=values, headers=headers)).status_code == 204
        assert (await client.get(base)).json()["name"] == "New"
        assert (await client.post("/sign-out", headers=headers)).status_code == 303
        client.cookies.set(API.session_cookie, issued.token)
        assert (await client.get(base)).status_code == 401
