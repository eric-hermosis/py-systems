from asyncio import gather
from secrets import token_urlsafe
from uuid import uuid4

import pytest
from joserfc.jwk import RSAKey
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from authorization.public import (
    Authorizations, Delegation, Exchange, InsufficientScope, InvalidGrant, InvalidScope, InvalidToken,
    WrongOrganization,
)
from authorization.server.adapters.clients import Clients
from authorization.server.adapters.grants import Grants
from authorization.server.adapters.tables import grants
from authorization.server.adapters.tokens import Tokens
from authorization.server.services.authorizations import challenge
from authorization.server.settings import Registration


CALLBACK = "https://reports.example/callback"


@pytest.fixture
def tokens() -> Tokens:
    return Tokens(
        issuer="https://test.local", audience="directory",
        private_key=RSAKey.generate_key().as_bytes(private=True),
    )


def service(session: AsyncSession, tokens: Tokens) -> Authorizations:
    client = Registration(
        id="reports", name="Reports", redirect_uri=CALLBACK,
        scopes=frozenset({"members.read"}), refreshable=True,
    )
    return Authorizations(Clients((client,)), Grants(session), tokens)


async def approve(oauth: Authorizations) -> Exchange:
    verifier = token_urlsafe(32)
    client = oauth.client("reports", redirect_uri=CALLBACK)
    consent = oauth.request(
        client, organization_id=uuid4(), scope="members.read", code_challenge=challenge(verifier),
    )
    code = await oauth.approve(consent, subject=uuid4(), member_id=uuid4(), context_id=uuid4())
    return Exchange(client.id, code=code, verifier=verifier, redirect_uri=CALLBACK)


async def test_binding_and_rollback(session: AsyncSession, tokens: Tokens) -> None:
    oauth = service(session, tokens)
    exchange = await approve(oauth)
    approved: Delegation = await oauth.identify(exchange)
    with pytest.raises(InvalidScope):
        oauth.request(
            oauth.client("reports"), organization_id=uuid4(), scope="admins.manage",
            code_challenge=challenge(token_urlsafe(32)),
        )
    with pytest.raises(InvalidGrant):
        await oauth.exchange(exchange, approved=approved._replace(subject=uuid4()))
    grant = await Grants(session).read(code=exchange.code)
    assert grant is not None and exchange.code and exchange.verifier
    await grant.redeem(exchange.code, challenge(exchange.verifier))
    await session.rollback()
    issued = await oauth.exchange(exchange, approved=approved)
    assert await oauth.verify(
        issued.access_token, organization_id=approved.organization_id, required=approved.scopes,
    ) == approved
    with pytest.raises(InsufficientScope):
        await oauth.verify(
            issued.access_token, organization_id=approved.organization_id, required=frozenset({"activity.read"}),
        )
    with pytest.raises(WrongOrganization):
        await oauth.verify(issued.access_token, organization_id=uuid4(), required=approved.scopes)


async def test_code_expiry(session: AsyncSession, tokens: Tokens) -> None:
    oauth = service(session, tokens)
    exchange = await approve(oauth)
    approved = await oauth.identify(exchange)
    command = (
        update(grants)
        .where(grants.columns.account_id == approved.subject)
        .values(code_expires_at=func.statement_timestamp())
    )
    await session.execute(command)
    with pytest.raises(InvalidGrant):
        await oauth.exchange(exchange, approved=approved)


@pytest.mark.parametrize("rotate", [False, True])
async def test_concurrent_reuse(engine: AsyncEngine, tokens: Tokens, rotate: bool) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    async with sessions() as session:
        oauth = service(session, tokens)
        exchange = await approve(oauth)
        approved = await oauth.identify(exchange)
        if rotate:
            issued = await oauth.exchange(exchange, approved=approved)
            exchange = Exchange("reports", refresh=issued.refresh_token)

    async def exchange_once() -> str | None:
        async with sessions() as session:
            try:
                result = await service(session, tokens).exchange(exchange, approved=approved)
            except InvalidGrant:
                return None
            return result.access_token

    results = await gather(exchange_once(), exchange_once())
    winner, = [item for item in results if item is not None]
    async with sessions() as session:
        with pytest.raises(InvalidToken):
            await service(session, tokens).verify(
                winner, organization_id=approved.organization_id, required=approved.scopes,
            )
