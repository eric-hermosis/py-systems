from base64 import urlsafe_b64encode
from collections.abc import AsyncIterator
from hashlib import sha256
from pathlib import Path
from re import search
from secrets import token_urlsafe
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit
from uuid import UUID, uuid4

from httpx import ASGITransport, AsyncClient, Response
from joserfc import jwt
from joserfc.jwk import RSAKey
from pytest_asyncio import fixture
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from application.bootstrap import DEMO_PASSWORD, register
from application.entrypoint import create_app
from authorization.public import Access
from authorization.server.adapters.roles import Roles
from authorization.server.settings import Registration, Settings as AuthorizationSettings
from organizations.server.adapters.organizations import Organizations
from organizations.server.services.administration import Administration
from server.adapters.accounts import Accounts
from server.services.authentication import Authentication
from server.settings import API, RateLimits, Settings

ORIGIN = "https://test.local"
CALLBACK = "https://client.example/callback"


def csrf(response: Response) -> str:
    match = search(r'name="csrf_token" value="([a-f0-9]{64})"', response.text)
    assert match is not None, response.status_code
    return match[1]


class Flow(NamedTuple):
    browser: AsyncClient
    client: AsyncClient
    subject: UUID
    owner: UUID
    organization: UUID
    member: UUID
    params: dict[str, str]
    verifier: str

    @property
    def base(self) -> str:
        return f"/api/organizations/{self.organization}"

    async def consent(self, decision: str = "approve") -> dict[str, str]:
        page = await self.browser.get("/oauth/authorize", params=self.params)
        assert page.status_code == 200
        assert "Reports" in page.text and str(self.subject) in page.text
        fields = {"csrf_token": csrf(page), "decision": decision}
        result = await self.browser.post("/oauth/authorize", params=self.params, data=fields)
        assert result.status_code == 303
        location = result.headers["location"]
        assert location.startswith(CALLBACK + "?")
        query = parse_qs(urlsplit(location).query, strict_parsing=True)
        assert query["state"] == [self.params["state"]]
        assert query["iss"] == [ORIGIN]
        repeated = await self.browser.post("/oauth/authorize", params=self.params, data=fields)
        assert repeated.status_code == 403
        return {key: values[0] for key, values in query.items()}

    async def exchange(self) -> dict[str, str]:
        response = await self.consent()
        return {
            "client_id": "reports", "grant_type": "authorization_code", "code": response["code"],
            "code_verifier": self.verifier, "redirect_uri": CALLBACK,
        }


@fixture
async def flow(engine: AsyncEngine, tmp_path: Path) -> AsyncIterator[Flow]:
    settings = Settings(api=API(origin=ORIGIN), limits=RateLimits(client=500))
    key = tmp_path / "signing.pem"
    key.write_bytes(RSAKey.generate_key().as_bytes(private=True))
    authorization = AuthorizationSettings(signing_key=key, clients=(
        Registration(
            id="reports", name="Reports", redirect_uri=CALLBACK,
            scopes={"activity.read", "members.read"}, refreshable=True,
        ),
        Registration(id="other", name="Other", redirect_uri=CALLBACK, scopes={"members.read"}),
    ))
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    username = uuid4().hex
    owner = uuid4()
    async with sessions() as session:
        subject = await register(session, settings, username)
    async with sessions() as session:
        admin = Administration(Organizations(session), Access(Roles()))
        organization = await admin.create("Example", owner, "Owner", "owner@example.org")
        invitation = await admin.invite(owner, organization, "Reader", "reader@example.org", "Auditor", 7)
        await admin.accept(subject, invitation)
        member = (await admin.workspace(subject, organization)).current.id
    app = create_app(settings, engine=engine, authorization=authorization)
    transport = ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        AsyncClient(transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}) as browser,
        AsyncClient(transport=transport, base_url=ORIGIN) as client,
    ):
        login = await browser.post("/sign-in", data={
            "username": username, "password": DEMO_PASSWORD, "csrf_token": csrf(await browser.get("/sign-in")),
        })
        assert login.status_code == 303
        verifier = token_urlsafe(32)
        params = {
            "client_id": "reports", "redirect_uri": CALLBACK, "state": token_urlsafe(32), "response_type": "code",
            "organization_id": str(organization), "scope": "members.read activity.read",
            "code_challenge_method": "S256",
            "code_challenge": urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("="),
        }
        yield Flow(browser, client, subject, owner, organization, member, params, verifier)


async def test_consent(flow: Flow) -> None:
    path = "/oauth/authorize"
    browser = flow.browser
    for override in ({"client_id": "random"}, {"redirect_uri": CALLBACK + "/"}, {"state": ""}):
        bad = await browser.get(path, params={**flow.params, **override})
        assert bad.status_code == 400 and "location" not in bad.headers
    for override, error in (
        ({"scope": "members.manage"}, "invalid_scope"),
        ({"client_id": "other"}, "invalid_scope"),
        ({"response_type": "token"}, "unsupported_response_type"),
        ({"organization_id": str(uuid4())}, "access_denied"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
    ):
        bad = await browser.get(path, params={**flow.params, **override})
        assert bad.status_code == 303
        assert parse_qs(urlsplit(bad.headers["location"]).query)["error"] == [error]
    landing = await browser.get(path, params=flow.params, headers={"Sec-Fetch-Site": "cross-site"})
    assert "Continue to review" in landing.text and "csrf_token" not in landing.text
    page = await browser.get(path, params=flow.params)
    assert (await browser.post(path, params=flow.params, data={"decision": "approve"})).status_code == 403
    changed = {**flow.params, "state": "changed"}
    fields = {"decision": "approve", "csrf_token": csrf(page)}
    assert (await browser.post(path, params=changed, data=fields)).status_code == 403
    denied = await flow.consent("deny")
    assert denied["error"] == "access_denied" and "code" not in denied


async def test_oauth(flow: Flow) -> None:
    client = flow.client
    metadata = (await client.get("/.well-known/oauth-authorization-server")).json()
    assert metadata["issuer"] == ORIGIN
    assert metadata["code_challenge_methods_supported"] == ["S256"]
    key, = (await client.get(metadata["jwks_uri"])).json()["keys"]
    assert set(key) == {"n", "e", "alg", "kid", "kty", "use"}
    path = metadata["token_endpoint"]
    exchange = await flow.exchange()
    for invalid in ({"code_verifier": token_urlsafe(32)}, {"redirect_uri": CALLBACK + "/"}, {"client_id": "other"}):
        failed = await client.post(path, data={**exchange, **invalid})
        assert failed.status_code == 400 and failed.json() == {"error": "invalid_grant"}
    response = await client.post(path, data=exchange)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store" and response.headers["pragma"] == "no-cache"
    tokens = response.json()
    assert tokens["token_type"] == "Bearer" and 0 < tokens["expires_in"] <= 300
    decoded = jwt.decode(tokens["access_token"], RSAKey.import_key(key), algorithms=["RS256"])
    assert decoded.header["typ"] == "at+jwt" and decoded.header["kid"] == key["kid"]
    assert decoded.claims["aud"] == ORIGIN + "/api/organizations"
    assert decoded.claims["sub"] == str(flow.subject)
    assert "context_id" not in decoded.claims
    headers = {"Authorization": "Bearer " + tokens["access_token"]}
    assert (await client.get(flow.base + "/members", headers=headers)).status_code == 200
    assert (await client.get(flow.base + "/activity", headers=headers)).status_code == 200
    assert (await client.get(f"/api/organizations/{uuid4()}/members", headers=headers)).status_code == 403
    assert (await flow.browser.get(flow.base + "/members")).status_code == 401
    assert (await flow.browser.get(flow.base, headers=headers)).status_code == 401
    assert (await client.get(flow.base, headers=headers)).status_code == 401
    assert (await client.get(flow.base + "/members", headers=list(headers.items()) * 2)).status_code == 400
    refresh = {"client_id": "reports", "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]}
    wide = await client.post(path, data={**refresh, "scope": "admins.manage"})
    assert wide.json() == {"error": "invalid_scope"}
    narrow = (await client.post(path, data={**refresh, "scope": "members.read"})).json()
    assert narrow["refresh_token"] != tokens["refresh_token"]
    limited = {"Authorization": "Bearer " + narrow["access_token"]}
    assert (await client.get(flow.base + "/members", headers=limited)).status_code == 200
    denied = await client.get(flow.base + "/activity", headers=limited)
    assert denied.status_code == 403 and "insufficient_scope" in denied.headers["www-authenticate"]
    assert (await client.post(path, data=refresh)).json() == {"error": "invalid_grant"}
    for credentials in (limited, headers):
        rejected = await client.get(flow.base + "/members", headers=credentials)
        assert rejected.status_code == 401 and "invalid_token" in rejected.headers["www-authenticate"]


async def test_revocation_and_signout(flow: Flow) -> None:
    client = flow.client
    for kind in ("access_token", "refresh_token"):
        tokens = (await client.post("/oauth/token", data=await flow.exchange())).json()
        headers = {"Authorization": "Bearer " + tokens["access_token"]}
        revoke = {"client_id": "reports", "token": tokens[kind]}
        assert (await client.post("/oauth/revoke", data={**revoke, "client_id": "other"})).status_code == 200
        assert (await client.get(flow.base + "/members", headers=headers)).status_code == 200
        for _ in range(2):
            assert (await client.post("/oauth/revoke", data=revoke)).status_code == 200
        assert (await client.get(flow.base + "/members", headers=headers)).status_code == 401

    tokens = (await client.post("/oauth/token", data=await flow.exchange())).json()
    profile = await flow.browser.get("/account", headers={"Accept": "application/json"})
    out = await flow.browser.post("/sign-out", headers={"X-CSRF-Token": profile.headers["x-csrf-token"]})
    assert out.status_code == 303
    headers = {"Authorization": "Bearer " + tokens["access_token"]}
    assert (await client.get(flow.base + "/members", headers=headers)).status_code == 401
    refresh = {"client_id": "reports", "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]}
    assert (await client.post("/oauth/token", data=refresh)).json() == {"error": "invalid_grant"}


async def test_live_policy(flow: Flow, engine: AsyncEngine) -> None:
    client = flow.client
    exchange = await flow.exchange()
    tokens = (await client.post("/oauth/token", data=exchange)).json()
    headers = {"Authorization": "Bearer " + tokens["access_token"]}
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        admin = Administration(Organizations(session), Access(Roles()))
        await admin.change(flow.owner, flow.organization, flow.member, "role", "Member")
        assert (await client.get(flow.base + "/activity", headers=headers)).status_code == 403
        assert (await client.get(flow.base + "/members", headers=headers)).status_code == 200
        await admin.change(flow.owner, flow.organization, flow.member, "suspend")
        assert (await client.get(flow.base + "/members", headers=headers)).status_code == 403
    refresh = {"client_id": "reports", "grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]}
    assert (await client.post("/oauth/token", data=refresh)).json() == {"error": "invalid_grant"}


async def test_token_endpoint_boundary(flow: Flow) -> None:
    client = flow.client
    path = "/oauth/token"
    data = await flow.exchange()
    assert (await client.post(path, data=data, headers={"Origin": "https://elsewhere"})).status_code == 403
    assert (await client.post(path, json=data)).status_code == 400
    for headers in ({"Cookie": "test=1"}, {"Sec-Fetch-Site": "cross-site"}):
        assert (await client.post(path, data=data, headers=headers)).status_code == 403
    basic = await client.post(path, data=data, headers={"Authorization": "Basic dGVzdDo="})
    assert basic.status_code == 401 and basic.json() == {"error": "invalid_client"}
    assert basic.headers["WWW-Authenticate"] == "Basic"
    assert (await client.post("/sign-in", data=data)).status_code == 403
    duplicate = await client.post(
        path, content="client_id=reports&client_id=reports",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert duplicate.json() == {"error": "invalid_request"}
    for grant_type in ("implicit", "password", "client_credentials"):
        rejected = await client.post(path, data={**data, "grant_type": grant_type})
        assert rejected.json() == {"error": "unsupported_grant_type"}
    tokens = (await client.post(path, data=data)).json()
    assert (await client.post(path, data=data)).json() == {"error": "invalid_grant"}
    headers = {"Authorization": "Bearer " + tokens["access_token"]}
    assert (await client.get(flow.base + "/members", headers=headers)).status_code == 401


async def test_disabled_account_cannot_use_or_refresh(flow: Flow, engine: AsyncEngine) -> None:
    issued = (await flow.client.post("/oauth/token", data=await flow.exchange())).json()
    headers = {"Authorization": "Bearer " + issued["access_token"]}
    async with async_sessionmaker(engine, expire_on_commit=False)() as session:
        accounts = Accounts(Settings().cryptography, session)
        assert await Authentication(accounts).set_enabled(flow.subject, enabled=False)
    assert (await flow.client.get(flow.base + "/members", headers=headers)).status_code == 401
    refresh = {"client_id": "reports", "grant_type": "refresh_token", "refresh_token": issued["refresh_token"]}
    assert (await flow.client.post("/oauth/token", data=refresh)).json() == {"error": "invalid_grant"}
