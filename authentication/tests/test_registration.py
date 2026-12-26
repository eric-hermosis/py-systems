from datetime import timedelta

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters import tables
from server.ports.accounts import Accounts
from server.ports.codes import Purpose
from server.services.authentication import Authentication
from server.services.registration import Registration


async def test_register_username(accounts: Accounts):
    registration = Registration(accounts)
    password = "a long test password"
    account = await registration.register(username="alice", password=password)
    assert await account.sessions.list() == []
    issued = await Authentication(accounts).login(username="alice", password=password)
    assert issued is not None and issued.account_id == account.id


async def test_register_email(accounts: Accounts):
    registration = Registration(accounts)
    authentication = Authentication(accounts)
    password = b"a long test password"
    address = "alice@EXAMPLE.COM"
    handle, code = await registration.request_code(client="first", email=address, password=password)
    assert await authentication.login(email=address, password=password) is None
    assert await registration.verify(handle, code, client="second") is None
    assert await registration.verify("0" * 64, code, client="first") is None

    account = await Registration(accounts).verify(handle, code, client="first")
    assert account is not None and await account.is_verified()
    assert await account.sessions.list() == []
    assert await registration.verify(handle, code, client="first") is None
    issued = await authentication.login(email="alice@example.com", password=password)
    assert issued is not None and issued.account_id == account.id


async def test_phone_registration_and_sign_in_are_separate(accounts: Accounts):
    registration = Registration(accounts)
    authentication = Authentication(accounts)
    number = "+12025550100"
    handle, code = await registration.request_code(client="first", phone=number)
    assert await authentication.request_code(phone=number) is None
    assert await authentication.login(phone=number, code=code) is None

    account = await registration.verify(handle, code, client="first")
    assert account is not None and await account.is_verified()
    assert await account.sessions.list() == []
    assert await authentication.login(phone=number, code=code) is None
    login = await authentication.request_code(phone=number)
    assert login is not None
    issued = await authentication.login(phone=number, code=login)
    assert issued is not None and issued.account_id == account.id


async def test_duplicate_registration_cannot_take_ownership(accounts: Accounts):
    registration = Registration(accounts)
    number = "+12025550100"
    first, code = await registration.request_code(client="first", phone=number)
    other, other_code = await registration.request_code(client="second", phone=number)
    assert await registration.verify(other, code, client="first") is None
    owner = await registration.verify(first, code, client="first")
    assert owner is not None
    assert await registration.verify(other, other_code, client="second") is None
    assert await accounts.registrations.read(other, client="second") is None
    found = await accounts.read(phone=number)
    assert found is not None and found.id == owner.id


async def test_registration_attempts_persist(accounts: Accounts, session: AsyncSession):
    registration = Registration(accounts)
    handle, code = await registration.request_code(client="first", phone="+12025550100")
    for _ in range(5):
        assert await registration.verify(handle, code + "0", client="first") is None
        await session.rollback()
    assert await registration.verify(handle, code, client="first") is None


async def test_registration_expires_with_its_code(accounts: Accounts, session: AsyncSession):
    registration = Registration(accounts)
    handle, code = await registration.request_code(client="first", phone="+12025550100")
    now = func.statement_timestamp()
    command = (
        update(tables.codes)
        .where(tables.codes.columns.code_id.in_(select(tables.registrations.columns.code_id)))
        .values(
            code_created_at=now - timedelta(minutes=11),
            code_expires_at=now - timedelta(minutes=1),
        )
    )
    await session.execute(command)
    assert await registration.verify(handle, code, client="first") is None


async def test_registration_bound_to_original_code(accounts: Accounts):
    account = await accounts.create()
    phone = await account.phones.create("+12025550100")
    await phone.codes.issue(purpose=Purpose.VERIFICATION)
    handle = await accounts.registrations.create(phone, client="first")
    pending = await accounts.registrations.read(handle, client="first")
    assert pending is not None
    _, original = pending
    replacement = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    assert not await original.verify(replacement, purpose=Purpose.VERIFICATION)
    assert await accounts.registrations.read(handle, client="first") is None
    second = await accounts.registrations.create(phone, client="first")
    await account.phones.delete(phone)
    assert await accounts.registrations.read(second, client="first") is None


async def test_registration_requires_usable_credentials(accounts: Accounts):
    registration = Registration(accounts)
    with pytest.raises(ValueError):
        await registration.register(username=" ", password="a long test password")
    with pytest.raises(ValueError):
        await registration.register(username="alice", password="short")
    with pytest.raises(TypeError):
        await registration.request_code(client="first")
    with pytest.raises(TypeError):
        await registration.request_code(client="first", email="a@example.com", phone="+12025550100")
    with pytest.raises(TypeError):
        await registration.request_code(client="first", email="a@example.com")
    with pytest.raises(ValueError):
        await registration.request_code(client="", phone="+12025550100")


async def test_failed_enrollment_rolls_back_with_request(accounts: Accounts, session: AsyncSession):
    registration = Registration(accounts)
    count = select(func.count()).select_from(tables.accounts)
    before = await session.scalar(count)
    with pytest.raises(ValueError):
        await registration.request_code(client="first", phone="invalid")
    await session.rollback()
    assert await session.scalar(count) == before


async def test_disabled_account_cannot_complete_registration(accounts: Accounts, session: AsyncSession):
    registration = Registration(accounts)
    handle, code = await registration.request_code(client="first", phone="+12025550100")
    pending = await accounts.registrations.read(handle, client="first")
    assert pending is not None
    account_id, _ = pending
    command = (
        update(tables.accounts)
        .where(tables.accounts.columns.account_id == account_id)
        .values(account_disabled_at=func.statement_timestamp())
    )
    await session.execute(command)
    assert await registration.verify(handle, code, client="first") is None
    account = await accounts.read(id=account_id)
    assert account is not None and not await account.is_verified()
