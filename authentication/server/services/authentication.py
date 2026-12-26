from server.ports.accounts import Account, Accounts
from server.ports.codes import Purpose
from server.ports.phones import Phone
from server.ports.sessions import Session


class Authentication:
    def __init__(self, accounts: Accounts) -> None:
        self._accounts = accounts

    async def _verified_phone(self, number: str) -> tuple[Account, Phone] | None:
        try:
            account = await self._accounts.read(phone=number)
        except ValueError:
            return None
        if account is None:
            return None

        phone = await account.phones.read(number)
        if phone is None:
            return None
        return account, phone

    async def request_code(self, *, phone: str) -> str | None:
        """Return a sign-in code for trusted delivery to a verified phone.

        Return None for an unavailable number. Never send this result back
        to the requesting client.
        """
        found = await self._verified_phone(phone)
        if found is None:
            return None

        account, verified_phone = found
        try:
            code = await verified_phone.codes.issue(purpose=Purpose.LOGIN)
        except ValueError:
            return None

        await account.save()
        return code

    async def login(
        self, *, password: str | bytes | None = None, code: str | None = None, **identifier: str
    ) -> Session | None:
        """Sign in by one supported identifier.

        Passwords work with username, email, phone and any additional
        password lookups configured on Accounts. A sign-in code requires
        a phone. Raise TypeError for unsupported combinations. Invalid
        credentials or malformed identifiers return None.
        """
        if len(identifier) != 1 or "id" in identifier:
            raise TypeError("Pass exactly one login identifier")
        if code is not None:
            if "phone" not in identifier or password is not None or not isinstance(code, str):
                raise TypeError("A sign-in code requires only a phone number")
            found = await self._verified_phone(identifier["phone"])
            if found is None:
                return None

            account, phone = found
            if not await phone.codes.verify(code, purpose=Purpose.LOGIN):
                await account.save()  # Persist the failed attempt.
                return None
        else:
            if not isinstance(password, (str, bytes)):
                raise TypeError("Supply a password or a phone sign-in code")
            try:
                account = await self._accounts.read(**identifier)
            except ValueError:
                account = None

            if account is None:
                await self._accounts.dummy_passwords.retain(password)
                return None
            if not await account.passwords.verify(password):
                return None

        session = await account.sessions.create()
        if session is None:
            return None

        await account.save()
        return session

    async def resume(self, token: str) -> tuple[Account, Session] | None:
        """Resume an active session and persist its activity time."""
        resumed = await self._accounts.resume(token)
        if resumed is None:
            return None

        account, session = resumed
        await account.save()
        return account, session

    async def logout(self, session: Session) -> None:
        """End an issued or resumed session. Repeated logouts have no effect."""
        account = await self._accounts.read(id=session.account_id)
        if account is None:
            return

        await account.sessions.delete(session)
        await account.save()
