from server.ports.accounts import Account, Accounts
from server.ports.sessions import Session


class Unauthorized(Exception):
    pass


class Conflict(Exception):
    pass


class Authentication:
    def __init__(self, accounts: Accounts) -> None:
        self.accounts = accounts

    async def login(self, principal: str, password: str) -> Session:
        if "@" in principal:
            account = await self.accounts.read(email=principal)
        else:
            account = await self.accounts.read(username=principal)

        if account is None:
            await self.accounts.password_hasher.dummy_verify(password)
            raise Unauthorized

        version = await account.passwords.verify_version(password)
        if version is None:
            raise Unauthorized

        session = await account.sessions.create(password_version=version)
        if session is None:
            raise Unauthorized
        return session

    async def logout(self, session: Session) -> None:
        account = await self.accounts.read(session=session)
        if account is not None:
            await account.sessions.delete(session)


class Registration:
    def __init__(self, accounts: Accounts) -> None:
        self.accounts = accounts

    async def register(
        self, username: str, password: str, email: str | None = None
    ) -> Account:
        """Register within the caller's transaction. New emails start unverified."""
        account = await self.accounts.create()
        await account.usernames.set(username)
        await account.passwords.set(password)
        if email is not None:
            await account.emails.create(email)
        return account


class Verification:
    ...
