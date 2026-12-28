from secrets import token_urlsafe
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from authorization.server.adapters.grants import Grants as PostgresGrants
from authorization.server.ports.grants import Delegation, Grants, InvalidGrant, Reused
from authorization.server.services.authorizations import challenge


async def test_exchange(session: AsyncSession) -> None:
    grants: Grants = PostgresGrants(session)
    delegation = Delegation(
        subject=uuid4(), organization_id=uuid4(), member_id=uuid4(), context_id=uuid4(),
        client_id="reports", scopes=frozenset({"members.read"}),
    )
    verifier = token_urlsafe(32)
    code = token_urlsafe(32)
    grant = await grants.create(
        delegation, redirect_uri="https://client.example/cb", code=code,
        challenge=challenge(verifier), refreshable=True,
    )
    await grant.save()
    assert await grants.read(code=token_urlsafe(32)) is None
    found = await grants.read(code=code)
    assert found is not None
    assert found.delegation == delegation
    with pytest.raises(InvalidGrant):
        await found.redeem(code, challenge(token_urlsafe(32)))
    refresh = await found.redeem(code, challenge(verifier))
    assert refresh is not None
    await found.save()
    active = await grants.read(refresh=refresh)
    assert active is not None
    with pytest.raises(InvalidGrant):
        await active.rotate(token_urlsafe(32))
    replacement = await active.rotate(refresh)
    assert replacement != refresh
    await active.save()
    replay = await grants.read(refresh=refresh)
    assert replay is not None
    with pytest.raises(Reused):
        await replay.rotate(refresh)
    await replay.revoke()
    await replay.save()
    assert await grants.read(refresh=replacement) is None
    assert await grants.read(id=grant.id) is None
