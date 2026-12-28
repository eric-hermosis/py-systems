from asyncio import to_thread
from collections.abc import Container
from secrets import token_hex

from zxcvbn import zxcvbn

from server.ports.accounts import Account, Accounts
from server.ports.codes import Purpose
from server.ports.limits import Action, Limits

_HANDLE_BYTES = 32


class InvalidCredentials(ValueError):
    """The submitted username or new password does not meet enrollment policy."""


class Registration:
    """Enroll a new account without creating a session or merging identities."""

    max_username_length = 128
    min_password_length = 15
    max_password_length = 72

    def __init__(
        self, accounts: Accounts, *, limits: Limits | None = None, blocklist: Container[str] = ()
    ) -> None:
        self._accounts = accounts
        self._limits = limits
        self._blocklist = blocklist

    async def _check_password(self, password: str | bytes) -> None:
        if not isinstance(password, (str, bytes)):
            raise TypeError("Expected a password")
        text = password.decode("utf-8") if isinstance(password, bytes) else password
        if not self.min_password_length <= len(text) <= self.max_password_length:
            raise InvalidCredentials("Use 15 to 72 characters for a new password")
        strength = await to_thread(zxcvbn, text)
        if strength["score"] < 3 or text in self._blocklist:
            raise InvalidCredentials("Choose a less predictable password")

    async def register(self, *, username: str, password: str | bytes) -> Account:
        """Create and save a username and password together."""
        if not isinstance(username, str):
            raise TypeError("Expected a username")
        if not username.strip() or len(username) > self.max_username_length:
            raise InvalidCredentials("Use a nonblank username of at most 128 characters")
        if self._limits is not None:
            await self._limits.check(Action.REGISTRATION, username)
        await self._check_password(password)

        account = await self._accounts.create()
        # Do the same password work before a username conflict can occur.
        await account.passwords.update(password)
        await account.update(username)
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
            await self._check_password(password)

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
        handle = token_hex(_HANDLE_BYTES)
        code = await contact.codes.issue(purpose=Purpose.VERIFICATION, binding=handle + client)
        await account.save()
        return handle, code

    async def verify(self, handle: str, code: str, *, client: str) -> Account | None:
        """Consume proof from the initiating client. Return None on rejection."""
        # A fixed-length handle keeps the boundary with the trusted client unambiguous.
        if not client or len(handle) != 2 * _HANDLE_BYTES or not handle.isascii():
            return None

        binding = handle + client
        account = await self._accounts.read(verification=binding)
        if account is None:
            return None

        accepted = await account.verify(code, binding=binding)
        # Rejections can record guesses, revocations or a lost ownership claim.
        await account.save()
        return account if accepted else None
