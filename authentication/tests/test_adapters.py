from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession 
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