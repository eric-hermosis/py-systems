from uuid import UUID, uuid4

from email_validator import EmailNotValidError
from sqlalchemy import ColumnElement, delete, insert, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.cryptography import Cryptography
from server.adapters.emails import Emails, email_digest
from server.adapters.passwords import Passwords
from server.adapters.sessions import Sessions
from server.adapters.tables import (
    accounts,
    active_sessions_view,
    current_usernames_view,
    verified_emails_view,
)
from server.adapters.usernames import Usernames, username_digest
from server.ports.accounts import Account as AccountPort, Accounts as AccountsPort
from server.ports.sessions import Session
from server.settings import IdentifierKeys


class Account:
    def __init__(
        self,
        pk: int,
        id: UUID,
        session: AsyncSession,
        keys: IdentifierKeys,
        hasher: Cryptography,
        lookup: ColumnElement[bool],
    ) -> None:
        self.pk = pk
        self.id = id
        self._session = session
        self.usernames = Usernames(pk, session, keys.username_hmac_key.get_secret_value())
        self.emails = Emails(pk, session, keys.email_hmac_key.get_secret_value())
        self.passwords = Passwords(pk, session, hasher)
        self.sessions = Sessions(pk, session, lookup)

    async def save(self) -> None:
        await self._session.commit()


class Accounts:
    def __init__(self, async_session: AsyncSession, keys: IdentifierKeys | None = None) -> None:
        self._session = async_session
        self._keys = keys or IdentifierKeys()
        self.password_hasher = Cryptography()

    async def create(self) -> Account:
        result = await self._session.execute(
            insert(accounts)
            .values(account_id=uuid4())
            .returning(accounts.columns.account_pk, accounts.columns.account_id)
        )
        pk, id = result.one()
        return Account(pk, id, self._session, self._keys, self.password_hasher, true())

    async def read(self, **kwargs: object) -> Account | None:
        """Look up an account by exactly one keyword: id, username, email or session."""
        # Mapping patterns also match supersets, so check the arity first.
        if len(kwargs) != 1:
            raise TypeError("Provide exactly one account lookup keyword")

        match kwargs:
            case {"id": UUID() as account_id}:
                lookup = accounts.columns.account_id == account_id
            case {"username": str() as username}:
                digest = username_digest(username, self._keys.username_hmac_key.get_secret_value())
                lookup = accounts.columns.account_pk.in_(
                    select(current_usernames_view.columns.account_pk)
                    .where(current_usernames_view.columns.username_hmac == digest)
                )
            case {"email": str() as address}:
                try:
                    digest = email_digest(address, self._keys.email_hmac_key.get_secret_value())
                except EmailNotValidError:
                    return None
                lookup = accounts.columns.account_pk.in_(
                    select(verified_emails_view.columns.account_pk)
                    .where(verified_emails_view.columns.email_hmac == digest)
                )
            case {"session": Session(id=UUID() as session_id)}:
                lookup = accounts.columns.account_pk.in_(
                    select(active_sessions_view.columns.account_pk)
                    .where(active_sessions_view.columns.session_id == session_id)
                )
            case _:
                raise TypeError("Expected id=UUID, username=str, email=str or session=Session")

        query = select(accounts.columns.account_pk, accounts.columns.account_id).where(lookup)
        if "id" not in kwargs:
            query = query.where(accounts.columns.account_disabled_at.is_(None))
        row = (await self._session.execute(query)).one_or_none()
        if row is None:
            return None
        return Account(*row, self._session, self._keys, self.password_hasher, lookup)

    async def delete(self, account: AccountPort) -> None:
        await self._session.execute(delete(accounts).where(accounts.columns.account_id == account.id))
