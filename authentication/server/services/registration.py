from server.ports.accounts import Account, Accounts
from server.ports.codes import Purpose


class Registration:
    """Enroll a new account without creating a session or merging identities."""

    def __init__(self, accounts: Accounts) -> None:
        self._accounts = accounts

    @staticmethod
    def _check_password(password: str | bytes) -> None:
        if not isinstance(password, (str, bytes)):
            raise TypeError("Expected a password")
        text = password.decode("utf-8") if isinstance(password, bytes) else password
        if len(text) < 15:
            raise ValueError("Use at least 15 characters for a new password")

    async def register(self, *, username: str, password: str | bytes) -> Account:
        """Create and save a username and password together."""
        if not isinstance(username, str):
            raise TypeError("Expected a username")
        if not username.strip():
            raise ValueError("A username cannot be blank")
        self._check_password(password)

        account = await self._accounts.create()
        await account.update(username)
        await account.passwords.update(password)
        await account.save()
        return account

    async def request_code(
        self,
        *,
        client: str,
        email: str | None = None,
        phone: str | None = None,
        password: str | bytes | None = None,
    ) -> tuple[str, str]:
        """Start enrollment and return (client handle, private delivery code).

        Supply a trusted client session identifier and exactly one contact.
        Email requires a password because email code sign-in is unavailable.
        Only send the code to the contact. Never return it to the client.
        """
        if not isinstance(client, str) or not client:
            raise ValueError("Expected a client session")
        if password is not None:
            self._check_password(password)

        if isinstance(email, str) and phone is None:
            if password is None:
                raise TypeError("Email registration requires a password")
            account = await self._accounts.create()
            contact = await account.emails.create(email)
        elif isinstance(phone, str) and email is None:
            account = await self._accounts.create()
            contact = await account.phones.create(phone)
        else:
            raise TypeError("Pass exactly one email or phone as a string")

        if password is not None:
            await account.passwords.update(password)
        code = await contact.codes.issue(purpose=Purpose.VERIFICATION)
        handle = await self._accounts.registrations.create(contact, client=client)
        await account.save()
        return handle, code

    async def verify(self, handle: str, code: str, *, client: str) -> Account | None:
        """Consume proof from the initiating client. Return None on rejection."""
        pending = await self._accounts.registrations.read(handle, client=client)
        if pending is None:
            return None

        account_id, codes = pending
        account = await self._accounts.read(id=account_id)
        if account is None:
            return None

        accepted = await codes.verify(code, purpose=Purpose.VERIFICATION)
        # Rejections can record guesses, revocations or a lost ownership claim.
        await account.save()
        return account if accepted else None
