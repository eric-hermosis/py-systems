from uuid import UUID

import pytest

from server.ports.accounts import Accounts

async def test_accounts(accounts: Accounts): 
    account = await accounts.create() 
    assert account.id is not None 
    found = await accounts.read(id=account.id)

    assert found is not None 
    assert found.id == account.id 

    missing = await accounts.read(id=UUID("00000000-0000-0000-0000-000000000000"))
    assert missing is None

    await accounts.delete(found) 
    deleted = await accounts.read(id=account.id) 
    assert deleted is None


async def test_passwords(accounts: Accounts):
    account = await accounts.create() 
    assert not await account.passwords.verify("first")

    await account.passwords.update("first")
    assert await account.passwords.verify("first")
    assert not await account.passwords.retain("first")

    await account.passwords.update("second")
    assert not await account.passwords.verify("first")
    assert await account.passwords.verify("second")


async def test_emails(accounts: Accounts):
    account = await accounts.create()
    assert await account.emails.list() == []
    assert await account.emails.read("alice@example.com") is None

    first = await account.emails.create("alice@EXAMPLE.COM")
    assert first.address == "alice@EXAMPLE.COM"
    assert first.created_at.tzinfo is not None
    assert first.verified_at is None
    assert not first.is_verified

    second = await account.emails.create("café@example.com")
    found = await accounts.read(id=account.id)
    assert found is not None
    email = await found.emails.read("alice@example.com")
    assert email is not None
    assert email.address == first.address
    assert email.created_at == first.created_at
    assert [item.address for item in await found.emails.list()] == [first.address, second.address]

    await found.emails.delete(email)
    assert await account.emails.read(first.address) is None
    assert await account.emails.read(second.address) is not None


async def test_emails_belong_to_one_account(accounts: Accounts):
    account = await accounts.create()
    other = await accounts.create()
    email = await account.emails.create("alice@example.com")
    assert await other.emails.read(email.address) is None
    assert await other.emails.list() == []

    await other.emails.create(email.address)
    await other.emails.delete(email)
    assert await account.emails.read(email.address) is not None
    assert await other.emails.read(email.address) is not None


async def test_invalid_email_address(accounts: Accounts):
    account = await accounts.create()
    with pytest.raises(ValueError):
        await account.emails.create("invalid")
    with pytest.raises(ValueError):
        await account.emails.read("invalid")
    assert await account.emails.list() == []