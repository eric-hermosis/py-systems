from hmac import digest

import pytest
from sqlalchemy import insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters import tables
from server.adapters.accounts import Accounts as PostgresAccounts
from server.adapters.codes import Codes
from server.ports.accounts import Accounts
from server.ports.codes import Purpose
from server.services.authentication import Authentication
from server.settings import Cryptography


async def test_add_password_provider(keys: Cryptography, session: AsyncSession):
    def employee_hmac(value: str) -> bytes:
        return digest(b"i" * 32, value.upper().encode("utf-8"), "sha256")

    accounts: Accounts = PostgresAccounts(keys, session, password_lookups={"employee_id": employee_hmac})
    authentication = Authentication(accounts)
    account = await accounts.create()
    await account.passwords.update("password")

    # Simulate enrollment by the application's employee directory adapter.
    account_pk = (
        select(tables.accounts.columns.account_pk)
        .where(tables.accounts.columns.account_id == account.id)
        .scalar_subquery()
    )
    identifiers = tables.identifiers_view
    enroll = (
        insert(identifiers)
        .values(
            account_pk=account_pk,
            provider_name="employee_id",
            identifier_value=b"E123",
            identifier_hmac=employee_hmac("E123"),
        )
        .returning(identifiers.columns.account_pk, identifiers.columns.identifier_pk)
    )
    with pytest.raises(IntegrityError):
        async with session.begin_nested():
            await session.execute(enroll)

    register = (
        insert(tables.providers)
        .values(provider_name="employee_id", provider_code_format="numeric")
    )
    await session.execute(register)
    row = (await session.execute(enroll)).one()
    assert await accounts.read(employee_id="E123") is None
    assert await account.emails.list() == []
    assert await account.phones.list() == []

    codes = Codes(row.account_pk, row.identifier_pk, "employee_id", keys, session)
    verification = await codes.issue(purpose=Purpose.VERIFICATION)
    assert verification.isdigit() and len(verification) == 8
    assert await codes.verify(verification, purpose=Purpose.VERIFICATION)
    assert not await account.is_verified()
    assert await authentication.login(employee_id="E123", password="wrong") is None
    issued = await authentication.login(employee_id="e123", password="password")
    assert issued is not None and issued.account_id == account.id

    # An application must opt in to password login for the new provider.
    unconfigured = Authentication(PostgresAccounts(keys, session))
    with pytest.raises(TypeError):
        await unconfigured.login(employee_id="e123", password="password")


@pytest.mark.parametrize("name", ["email", "session", "verification"])
def test_password_lookup_cannot_override_builtins(name: str, keys: Cryptography, session: AsyncSession):
    with pytest.raises(ValueError, match="built-in keyword"):
        PostgresAccounts(keys, session, password_lookups={name: str.encode})


async def test_provider_settings_apply_to_existing_identifiers(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    email = await account.emails.create("alice@example.com")
    phone = await account.phones.create("+12025550100")
    verification = await email.codes.issue(purpose=Purpose.VERIFICATION)
    assert await email.codes.verify(verification, purpose=Purpose.VERIFICATION)
    verification = await phone.codes.issue(purpose=Purpose.VERIFICATION)
    assert await phone.codes.verify(verification, purpose=Purpose.VERIFICATION)
    assert [item.address for item in await account.emails.list()] == [email.address]
    assert [item.number for item in await account.phones.list()] == [phone.number]

    code = await phone.codes.issue(purpose=Purpose.LOGIN)
    settings = (
        update(tables.providers)
        .where(tables.providers.columns.provider_name == "phone")
    )
    await session.execute(settings.values(provider_login_codes=False))
    assert await Authentication(accounts).request_code(phone=phone.number) is None
    assert not await phone.codes.verify(code, purpose=Purpose.LOGIN)
    with pytest.raises(ValueError):
        await phone.codes.issue(purpose=Purpose.LOGIN)
    assert (await accounts.read(phone=phone.number)).id == account.id

    await session.execute(settings.values(provider_enabled=False, provider_login_codes=True))
    assert await accounts.read(phone=phone.number) is None
    assert await Authentication(accounts).request_code(phone=phone.number) is None
    assert not await phone.codes.verify(code, purpose=Purpose.LOGIN)
    assert (await accounts.read(email=email.address)).id == account.id
    assert await account.phones.read(phone.number) is not None


async def test_code_purposes_for_both_contacts(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    email = await account.emails.create("alice@example.com")
    phone = await account.phones.create("+12025550100")

    for contact in (email, phone):
        verification = await contact.codes.issue(purpose=Purpose.VERIFICATION)
        assert not await contact.codes.verify(verification, purpose=Purpose.LOGIN)
        assert not contact.is_verified
        assert await contact.codes.verify(verification, purpose=Purpose.VERIFICATION)
        assert contact.is_verified

    with pytest.raises(ValueError):
        await email.codes.issue(purpose=Purpose.LOGIN)
    command = (
        update(tables.providers)
        .where(tables.providers.columns.provider_name == "email")
        .values(provider_login_codes=True)
    )
    await session.execute(command)

    for contact in (email, phone):
        verified_at = contact.verified_at
        login = await contact.codes.issue(purpose=Purpose.LOGIN)
        assert not await contact.codes.verify(login, purpose=Purpose.VERIFICATION)
        assert await contact.codes.verify(login, purpose=Purpose.LOGIN)
        assert contact.verified_at == verified_at
        assert not await contact.codes.verify(login, purpose=Purpose.LOGIN)


async def test_disabled_username_preserves_history(accounts: Accounts, session: AsyncSession):
    account = await accounts.create()
    await account.update("first")
    settings = (
        update(tables.providers)
        .where(tables.providers.columns.provider_name == "username")
    )
    await session.execute(settings.values(provider_enabled=False))
    assert await accounts.read(username="first") is None
    await account.update("second")
    await session.execute(settings.values(provider_enabled=True))
    assert await accounts.read(username="first") is None
    assert (await accounts.read(username="second")).id == account.id
