import re
from hashlib import sha256
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
from pytest_asyncio import fixture
from sqlalchemy.ext.asyncio import AsyncEngine

from server.controllers.dependencies import get_authentication
from server.entrypoint import create_app
from server.ports.accounts import Accounts
from server.settings import API, Cryptography, Database, RateLimits, Settings

ORIGIN = "https://auth.example.test"
PASSWORD = "Rain over the coastal mountains, 803!"


@fixture
def settings(keys: Cryptography) -> Settings:
    return Settings(
        database=Database(account="test", name="test", password="unused"),
        api=API(origin=ORIGIN),
        cryptography=keys,
        limits=RateLimits(client=100, login=5, registration=4, window_seconds=60),
    )


@fixture
async def app(engine: AsyncEngine, settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(settings, engine=engine)
    async with application.router.lifespan_context(application):
        yield application


def browser(app: FastAPI) -> AsyncClient:
    transport = ASGITransport(app=app, client=(f"2001:db8::{uuid4().hex[:4]}", 12345))
    return AsyncClient(transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN})


@fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with browser(app) as client:
        yield client


def token(response: Response) -> str:
    assert response.status_code == 200
    match = re.search('name="csrf_token" value="([0-9a-f]{64})"', response.text)
    assert match is not None
    return match.group(1)


async def submit(client: AsyncClient, path: str, username: str, password: str = PASSWORD) -> Response:
    form = await client.get(path)
    data = {"username": username, "password": password, "csrf_token": token(form)}
    return await client.post(path, data=data)


async def enroll(client: AsyncClient) -> str:
    username = uuid4().hex
    created = await submit(client, "/sign-up", username)
    assert created.status_code == 303 and created.headers["location"] == "/sign-in"
    assert API.session_cookie not in client.cookies
    return username


async def test_browser_session(client: AsyncClient, accounts: Accounts):
    assert (await client.get("/account")).status_code == 401
    username = await enroll(client)
    account = await accounts.read(username=username)
    assert account is not None and await account.sessions.list() == []
    await account.save()

    issued = await submit(client, "/sign-in", username)
    assert issued.status_code == 303 and issued.headers["location"] == "/account"
    assert API.pre_session_cookie not in client.cookies
    cookie = next(h for h in issued.headers.get_list("set-cookie") if h.startswith(API.session_cookie))
    for attribute in ("Secure", "HttpOnly", "SameSite=strict", "Path=/"):
        assert attribute in cookie
    assert "Domain=" not in cookie
    bearer = client.cookies[API.session_cookie]
    cross_site = await client.get("/account", headers={"Sec-Fetch-Site": "cross-site"})
    assert cross_site.status_code == 403

    page = await client.get("/account")
    csrf = token(page)
    assert str(account.id) in page.text and bearer not in page.text
    assert page.headers["cache-control"] == "no-store"
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
    assert "max-age=" in page.headers["strict-transport-security"]
    profile = await client.get("/account", headers={"Accept": "application/json"})
    assert profile.json() == {"id": str(account.id), "verified": False}
    assert profile.headers["x-csrf-token"] == csrf
    sessions = await client.get("/account/sessions")
    assert sessions.headers["x-csrf-token"] == csrf
    [session] = sessions.json()
    assert session["current"] and "token" not in session and bearer not in sessions.text
    assert (await client.post("/sign-out")).status_code == 403
    assert (await client.get("/sign-out")).status_code == 405
    out = await client.post("/sign-out", data={"csrf_token": csrf})
    assert out.status_code == 303 and out.headers["location"] == "/sign-in"
    assert API.session_cookie not in client.cookies
    assert await account.sessions.list() == []
    client.cookies.set(API.session_cookie, bearer)
    assert (await client.get("/account")).status_code == 401


async def test_registration_conflict_and_login_rejection_are_generic(client: AsyncClient):
    username = uuid4().hex
    first = await submit(client, "/sign-up", username)
    second = await submit(client, "/sign-up", username, "Elderberry, wolfram 2975, postcard")
    assert first.status_code == second.status_code == 303
    assert first.headers["location"] == second.headers["location"] == "/sign-in"
    assert first.content == second.content
    assert API.session_cookie not in client.cookies

    invalid = "different password secret"
    for name in (username, uuid4().hex):
        failure = await submit(client, "/sign-in", name, invalid)
        assert failure.status_code == 401
        assert "Invalid credentials" in failure.text
        assert name not in failure.text and invalid not in failure.text
        assert API.session_cookie not in client.cookies

    assert (await submit(client, "/sign-in", username)).status_code == 303


@pytest.mark.parametrize("path", ["/sign-in", "/sign-up"])
async def test_pre_session_csrf(app: FastAPI, client: AsyncClient, path: str):
    page = await client.get(path)
    csrf = token(page)
    cookie = client.cookies[API.pre_session_cookie]
    assert csrf != cookie and csrf not in page.headers["set-cookie"]
    assert cookie not in page.text
    fields = {"username": uuid4().hex, "password": PASSWORD}
    assert (await client.post(path, data=fields)).status_code == 403
    assert (await client.post(path, data={**fields, "csrf_token": cookie})).status_code == 403
    fields["csrf_token"] = csrf
    async with browser(app) as second:
        assert (await second.post(path, data=fields)).status_code == 403
        await second.get(path)
        assert (await second.post(path, data=fields)).status_code == 403
    for headers in (
        {"Origin": "https://auth.example.test.evil.test"},
        {"Origin": "https://other.example.test"},
        {"Origin": "http://auth.example.test"},
        {"Origin": "https://auth.example.test:444"},
        {"Origin": "null", "Referer": ORIGIN},
        {"Sec-Fetch-Site": "cross-site"},
        {"Sec-Fetch-Site": "same-site"},
    ):
        assert (await client.post(path, data=fields, headers=headers)).status_code == 403
    del client.headers["origin"]
    assert (await client.post(path, data=fields)).status_code == 403
    bad = {"Referer": ORIGIN + "@other.example.test"}
    assert (await client.post(path, data=fields, headers=bad)).status_code == 403
    client.headers["Referer"] = ORIGIN + path
    accepted = await client.post(path, data=fields)
    assert accepted.status_code == (303 if path == "/sign-up" else 401)
    replay = await client.post(path, data=fields, headers={"cookie": f"{API.pre_session_cookie}={cookie}"})
    assert replay.status_code == 403


async def test_session_ownership_csrf_and_revocation(app: FastAPI, client: AsyncClient):
    name = await enroll(client)
    await submit(client, "/sign-in", name)
    async with browser(app) as other, browser(app) as foreign:
        await submit(other, "/sign-in", name)
        other_csrf = token(await other.get("/account"))
        foreign_name = await enroll(foreign)
        await submit(foreign, "/sign-in", foreign_name)
        foreign_id = (await foreign.get("/account/sessions")).json()[0]["id"]
        listed = await client.get("/account/sessions")
        csrf = listed.headers["x-csrf-token"]
        assert csrf != other_csrf
        first, second = listed.json()
        assert first["current"] and not second["current"]
        base = "/account/sessions/"
        endpoint = base + second["id"]
        assert (await client.delete(endpoint)).status_code == 403
        assert (await client.delete(endpoint, headers={"X-CSRF-Token": other_csrf})).status_code == 403
        headers = {"X-CSRF-Token": csrf}
        assert (await client.delete(base + foreign_id, headers=headers)).status_code == 404
        assert (await foreign.get("/account")).status_code == 200
        assert (await client.delete(endpoint, headers={**headers, "Origin": "https://evil.test"})).status_code == 403
        assert (await other.get("/account")).status_code == 200
        assert (await client.delete(endpoint, headers=headers)).status_code == 204
        assert (await client.delete(endpoint, headers=headers)).status_code == 404
        assert (await other.get("/account")).status_code == 401
        assert (await client.post("/sign-out", data={"csrf_token": other_csrf})).status_code == 403
        assert (await client.get("/account")).status_code == 200
        revoked = await client.post(base + first["id"] + "/revoke", data={"csrf_token": csrf})
        assert revoked.status_code == 303 and revoked.headers["location"] == "/sign-in"
        assert API.session_cookie not in client.cookies


async def test_bounded_forms_and_secret_safe_errors(client: AsyncClient, app: FastAPI, caplog):
    username = uuid4().hex
    secret = "Synthetic _ PRIVATE " + username
    csrf = token(await client.get("/sign-up"))
    fields = {"username": username, "password": secret, "csrf_token": csrf}
    bad = await client.post("/sign-up", data={**fields, "provider": secret})
    assert bad.status_code == 422
    assert secret not in bad.text
    assert (await client.post("/sign-up", json=fields)).status_code == 415
    oversized = await client.post("/sign-up", data={**fields, "password": secret * 500})
    assert oversized.status_code == 413

    async def chunks():
        for _ in range(8):
            yield b"x" * 4096

    chunked = await client.post(
        "/sign-up", content=chunks(), headers={"content-type": "application/x-www-form-urlencoded"}
    )
    assert chunked.status_code == 413
    for password in ("short", "passwordpassword", "x" * 73):
        rejected = await submit(client, "/sign-up", username, password)
        assert rejected.status_code == 422 and password not in rejected.text

    def unavailable():
        raise RuntimeError(secret)

    app.dependency_overrides[get_authentication] = unavailable
    failed = await submit(client, "/sign-in", username, secret)
    assert failed.status_code == 500
    assert secret not in failed.text and secret not in caplog.text
    assert failed.headers["cache-control"] == "no-store"


async def test_configured_https_origin(client: AsyncClient):
    assert (await client.get("http://auth.example.test/sign-in")).status_code == 400
    headers = {"Host": "other.example.test", "X-Forwarded-Host": "auth.example.test"}
    assert (await client.get("/sign-in", headers=headers)).status_code == 400
    form = await client.get("/sign-in?state=https://evil.test")
    assert "evil.test" not in form.text
    assert "google" not in form.text.lower()
    assert (await client.get("/api/callback/google")).status_code == 404
    assert (await client.get("/api/login/basic")).status_code == 404


async def test_username_throttle_across_apps(client: AsyncClient, settings: Settings, engine: AsyncEngine):
    username = await enroll(client)
    for _ in range(settings.limits.login):
        assert (await submit(client, "/sign-in", username, "wrong")).status_code == 401

    second = create_app(settings, engine=engine)
    async with second.router.lifespan_context(second), browser(second) as another:
        blocked = await submit(another, "/sign-in", username)
        assert blocked.status_code == 429
        assert 1 <= int(blocked.headers["retry-after"]) <= settings.limits.window_seconds
        assert API.session_cookie not in another.cookies
        assert (await submit(another, "/sign-in", uuid4().hex, "wrong")).status_code == 401


async def test_address_throttle_ignores_forwarded_input(settings: Settings, engine: AsyncEngine):
    settings.limits.client = 2
    application = create_app(settings, engine=engine)
    async with application.router.lifespan_context(application), browser(application) as client:
        assert (await client.get("/sign-in")).status_code == 200
        assert (await client.get("/sign-up")).status_code == 200
        blocked = await client.get("/sign-in", headers={"X-Forwarded-For": "10.2.3.4"})
        assert blocked.status_code == 429


async def test_registration_blocklist_and_attempts(settings: Settings, engine: AsyncEngine, tmp_path):
    path = tmp_path / "blocked"
    path.write_text(sha256(PASSWORD.encode("utf-8")).hexdigest() + "\n")
    settings.password_blocklist = path
    settings.limits.registration = 1
    application = create_app(settings, engine=engine)
    username = uuid4().hex
    async with application.router.lifespan_context(application), browser(application) as client:
        blocked = await submit(client, "/sign-up", username)
        assert blocked.status_code == 422
        assert PASSWORD not in blocked.text
        another = "Ropes in the garden, 静かな波 428!"
        limited = await submit(client, "/sign-up", username, another)
        assert limited.status_code == 429
        assert (await submit(client, "/sign-up", uuid4().hex, another)).status_code == 303


async def test_capacity_rejection_leaves_pre_session_usable(settings: Settings, engine: AsyncEngine):
    settings.api.password_workers = 1
    application = create_app(settings, engine=engine)
    async with application.router.lifespan_context(application), browser(application) as client:
        form = await client.get("/sign-in")
        fields = {"username": uuid4().hex, "password": PASSWORD, "csrf_token": token(form)}
        async with application.state.password_slots:
            assert (await client.post("/sign-in", data=fields)).status_code == 503
        assert (await client.post("/sign-in", data=fields)).status_code == 401


async def test_valid_login_retires_pre_session(client: AsyncClient):
    username = await enroll(client)
    csrf = token(await client.get("/sign-in"))
    pre = client.cookies[API.pre_session_cookie]
    fields = {"username": username, "password": PASSWORD, "csrf_token": csrf}
    response = await client.post("/sign-in", data=fields)
    assert response.status_code == 303 and pre != client.cookies[API.session_cookie]
    assert (await client.post("/sign-out", data={"csrf_token": csrf})).status_code == 403
    replay = await client.post("/sign-in", data=fields, headers={"cookie": f"{API.pre_session_cookie}={pre}"})
    assert replay.status_code == 403
    assert (await client.get("/account")).status_code == 200
