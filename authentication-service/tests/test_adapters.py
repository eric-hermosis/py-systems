from uuid import UUID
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

async def test_credentials(accounts: Accounts): 
    account = await accounts.create() 
    await account.credentials.add("test_username", "test_password")
    assert await account.credentials.verify("test_username", "test_password")

async def test_sessions(accounts: Accounts): 
    account = await accounts.create() 
    session = await account.sessions.create()
    assert session
    same = await account.sessions.read(id=session.id)
    assert same
    assert session.id == same.id
    await account.sessions.delete(session)
    none = await account.sessions.read(id=session.id)
    assert none is None
     
async def test_account_isolation(accounts: Accounts):
    alice = await accounts.create()
    bob = await accounts.create()
    await bob.credentials.add("bob", "test_password")
    assert not await alice.credentials.verify("bob", "test_password")

    session = await bob.sessions.create()
    assert await alice.sessions.read(session.id) is None
    await alice.sessions.delete(session)
    assert await bob.sessions.read(session.id) is not None
