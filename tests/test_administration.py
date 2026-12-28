from asyncio import gather
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, update
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from authorization.public import Access
from authorization.server.adapters.roles import Roles
from organizations.server.adapters.organizations import Organizations
from organizations.server.adapters.tables import invitations
from organizations.server.ports.organizations import Conflict, Denied
from organizations.server.services.administration import Administration


async def test_membership(session: AsyncSession) -> None:
    admin = Administration(Organizations(session), Access(Roles()))
    owner, user = uuid4(), uuid4()
    organization = await admin.create("Example", owner, "Owner", "owner@example.org")
    code = await admin.invite(owner, organization, "Alex", "alex@example.org", "Member", 7)
    assert await admin.accept(user, code) == organization
    member = (await admin.workspace(user, organization)).current
    assert member.role == "Member"
    with pytest.raises(Conflict):
        await admin.accept(uuid4(), code)
    with pytest.raises(Denied):
        await admin.invite(user, organization, "Bad", "bad@example.org", "Admin", 1)

    await admin.change(owner, organization, member.id, "suspend")
    with pytest.raises(Denied):
        await admin.workspace(user, organization)
    await admin.change(owner, organization, member.id, "restore")
    await admin.change(owner, organization, member.id, "role", "Admin")
    assert (await admin.workspace(user, organization)).current.role == "Admin"
    await admin.change(owner, organization, member.id, "remove")
    with pytest.raises(Conflict):
        await admin.change(owner, organization, member.id, "restore")
    assert await admin.list(user) == []


async def test_single_use(engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    owner = uuid4()
    async with sessions() as session:
        admin = Administration(Organizations(session), Access(Roles()))
        organization = await admin.create("Race", owner, "Owner", "owner@example.org")
        code = await admin.invite(owner, organization, "Alex", "alex@example.org", "Member", 1)

    async def accept() -> bool:
        async with sessions() as session:
            try:
                await Administration(Organizations(session), Access(Roles())).accept(uuid4(), code)
            except Conflict:
                return False
            return True

    assert sum(await gather(accept(), accept())) == 1


async def test_ownership_and_scope(session: AsyncSession) -> None:
    service = Administration(Organizations(session), Access(Roles()))
    owner, admin = uuid4(), uuid4()
    first = await service.create("First", owner, "Owner", "owner@example.org")
    second = await service.create("Second", owner, "Owner", "owner@example.org")
    code = await service.invite(owner, first, "Admin", "admin@example.org", "Admin", 1)
    await service.accept(admin, code)
    data = await service.workspace(owner, first)
    manager = data.members[1]
    with pytest.raises(Denied):
        await service.change(owner, first, data.current.id, "remove")
    with pytest.raises(Denied):
        await service.change(admin, first, data.current.id, "suspend")
    with pytest.raises(Denied):
        await service.invite(admin, first, "Peer", "peer@example.org", "Admin", 1)
    with pytest.raises(Denied):
        await service.workspace(admin, second)
    with pytest.raises(Denied):
        await service.change(owner, second, manager.id, "remove")
    await service.change(owner, first, manager.id, "transfer")
    assert (await service.workspace(admin, first)).current.role == "Owner"
    assert (await service.workspace(owner, first)).current.role == "Admin"
    assert (await service.workspace(owner, second)).current.role == "Owner"
    with pytest.raises(Denied):
        await service.rename(owner, first, "Wrong owner")
    await service.rename(admin, first, "New name")
    assert (await service.workspace(owner, first)).name == "New name"


async def test_revoke_and_existing_membership(session: AsyncSession) -> None:
    service = Administration(Organizations(session), Access(Roles()))
    owner, guest = uuid4(), uuid4()
    id = await service.create("Example", owner, "Owner", "owner@example.org")
    code = await service.invite(owner, id, "Alex", "Alex@example.org", "Member", 7)
    with pytest.raises(Conflict):
        await service.invite(owner, id, "Other", "alex@example.org", "Member", 7)
    with pytest.raises(Conflict):
        await service.accept(owner, code)
    pending = (await service.workspace(owner, id)).invitations
    assert len(pending) == 1
    await service.revoke(owner, id, pending[0].id)
    with pytest.raises(Conflict):
        await service.accept(guest, code)
    next_code = await service.invite(owner, id, "Alex", "alex@example.org", "Member", 7)
    await service.accept(guest, next_code)
    limited = await service.workspace(guest, id)
    assert limited.activity == [] and limited.invitations == []
    assert (await service.workspace(owner, id)).activity[0].action == "Accepted invitation"


async def test_rollback_preserves_invitation(engine: AsyncEngine) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    owner = uuid4()
    async with sessions() as session:
        service = Administration(Organizations(session), Access(Roles()))
        id = await service.create("Example", owner, "Owner", "owner@example.org")
        code = await service.invite(owner, id, "Alex", "alex@example.org", "Auditor", 1)
    async with sessions() as session:
        root = await Organizations(session).invited(code)
        assert root is not None
        assert await root.invitations.accept(code) is not None
        # Simulate exiting before the membership is created and root.save() runs.
    async with sessions() as session:
        assert await Administration(Organizations(session), Access(Roles())).accept(uuid4(), code) == id


async def test_expiration(session: AsyncSession) -> None:
    owner = uuid4()
    service = Administration(Organizations(session), Access(Roles()))
    id = await service.create("Expiry", owner, "Owner", "owner@example.org")
    code = await service.invite(owner, id, "Lee", "lee@example.org", "Member", 1)
    invitation = (await service.workspace(owner, id)).invitations[0]
    command = (
        update(invitations)
        .where(invitations.columns.invitation_id == invitation.id)
        .values(
            invitation_created_at=func.statement_timestamp() - timedelta(days=2),
            invitation_expires_at=func.statement_timestamp() - timedelta(days=1),
        )
    )
    await session.execute(command)
    assert (await service.workspace(owner, id)).invitations == []
    with pytest.raises(Conflict):
        await service.accept(uuid4(), code)
