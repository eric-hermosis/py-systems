from server.ports.accounts import Account, Accounts
from server.ports.sessions import Session

class Unauthorized(Exception):
    pass

class Conflict(Exception):
    pass 

class Authentication:
    def __init__(self, accounts: Accounts) -> None:
        self.accounts = accounts

    async def login(self, username: str, password: str) -> Session:
        account = await self.accounts.read(username=username)
        if account is None:
            await self.accounts.passwords.retain(password) 
            raise Unauthorized

        if not await account.credentials.verify(username, password):
            raise Unauthorized

        return await account.sessions.create()

    async def logout(self, session: Session) -> None:
        account = await self.accounts.read(session=session)
        if account is not None:
            await account.sessions.delete(session) 

class Registration:
    def __init__(self, accounts: Accounts) -> None:
        self.accounts = accounts

    async def register(self, username: str, password: str) -> Account:
        account = await self.accounts.create()
        await account.credentials.add(username, password)
        return account

class Verification:
    ...