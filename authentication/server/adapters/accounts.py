from collections.abc import Callable, Mapping
from hmac import digest
from uuid import UUID, uuid4

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.emails import Emails, address_hmac
from server.adapters.passwords import Passwords
from server.adapters.phones import Phones, number_hmac
from server.adapters.registrations import Registrations
from server.adapters.sessions import Session, Sessions, recently_used, token_hash
from server.adapters.tables import (
    accounts,
    active_sessions_view,
    identifiers_view,
    login_identifiers_view,
    schema_functions,
    sessions,
)
from server.ports import accounts as account_ports
from server.ports import sessions as session_ports
from server.settings import Cryptography


def _username_hmac(username: str, cryptography: Cryptography) -> bytes:
    key = cryptography.username_hmac_key.get_secret_value()
    return digest(key, username.encode("utf-8"), "sha256")


class Account(account_ports.Account):
    def __init__(
        self,
        id: UUID,
        pk: int,
        cryptography: Cryptography,
        async_session: AsyncSession,
    ) -> None:
        self.id = id
        self.pk = pk
        self.emails = Emails(pk, cryptography, async_session)
        self.passwords = Passwords(pk, async_session)
        self.phones = Phones(pk, cryptography, async_session)
        self.sessions = Sessions(pk, id, async_session)
        self._async_session = async_session
        self._identifier_keys = cryptography

    async def is_verified(self) -> bool:
        verified = (
            select(identifiers_view.columns.identifier_pk)
            .where(identifiers_view.columns.account_pk == self.pk)
            .where(identifiers_view.columns.provider_name.in_(("email", "phone")))
            .where(identifiers_view.columns.identifier_verified_at.is_not(None))
            .exists()
        )
        result = await self._async_session.execute(select(verified))
        return result.scalar_one()

    async def update(self, username: str) -> None:
        hmac = _username_hmac(username, self._identifier_keys)
        current_version = (
            select(login_identifiers_view.columns.identifier_version)
            .where(login_identifiers_view.columns.account_pk == self.pk)
            .where(login_identifiers_view.columns.provider_name == "username")
            .scalar_subquery()
        )

        await self._async_session.execute(
            select(schema_functions.append_username_function(
                self.pk, func.coalesce(current_version, 0), hmac
            ))
        )

    async def save(self) -> None:
        await self._async_session.commit()


class Accounts(account_ports.Accounts):
    def __init__(
        self,
        cryptography: Cryptography,
        async_session: AsyncSession,
        *,
        password_lookups: Mapping[str, Callable[[str], bytes]] | None = None,
    ) -> None:
        """Additional password lookups map each provider's input to its stored identifier digest."""
        self._async_session = async_session
        self._identifier_keys = cryptography
        self._password_lookups = dict(password_lookups or {})
        if self._password_lookups.keys() & {"id", "username", "email", "phone", "password", "code", "self"}:
            raise ValueError("A password lookup cannot replace a built-in keyword")
        self.dummy_passwords = Passwords(0, async_session)
        self.registrations = Registrations(cryptography, async_session)
 
    async def create(self) -> account_ports.Account:
        account_id = uuid4()
        command = (
            insert(accounts)
                .values(account_id=account_id)
                .returning(
                    accounts.columns.account_pk,
                    accounts.columns.account_id,
            )
        )

        result = await self._async_session.execute(command)
        row = result.one()

        return Account( 
            id=row.account_id,
            pk=row.account_pk,
            cryptography=self._identifier_keys,
            async_session=self._async_session
        )

    async def read(self, *args: UUID, **lookup: UUID | str) -> account_ports.Account | None:
        if len(args) + len(lookup) != 1:
            raise TypeError("Expected one account ID or login identifier")
        if args:
            lookup["id"] = args[0]

        provider, value = next(iter(lookup.items()))
        if provider == "id" and isinstance(value, UUID):
            query = (
                select(accounts.columns.account_pk, accounts.columns.account_id)
                .where(accounts.columns.account_id == value)
            )
        else:
            match provider, value:
                case "username", str():
                    key = _username_hmac(value, self._identifier_keys)
                case "email", str():
                    key = address_hmac(value, self._identifier_keys)
                case "phone", str():
                    key = number_hmac(value, self._identifier_keys)
                case _, str() if provider in self._password_lookups:
                    key = self._password_lookups[provider](value)
                case _:
                    raise TypeError("Expected id=UUID or a supported login identifier as a string")

            current = login_identifiers_view
            query = (
                select(current.columns.account_pk, current.columns.account_id)
                .where(current.columns.account_disabled_at.is_(None))
                .where(current.columns.provider_enabled.is_(True))
                .where(current.columns.provider_name == provider)
                .where(current.columns.identifier_hmac == key)
            )

        result = await self._async_session.execute(query)
        row = result.one_or_none()

        if row is None:
            return None

        return Account(
            id=row.account_id,
            pk=row.account_pk,
            cryptography=self._identifier_keys,
            async_session=self._async_session,
        )

    async def resume(self, token: str) -> tuple[account_ports.Account, session_ports.Session] | None:
        hashed = token_hash(token)
        if hashed is None:
            return None

        active = active_sessions_view
        command = (
            update(sessions)
            .where(active.columns.session_token_hash == hashed)
            .where(recently_used())
            .where(sessions.columns.session_pk == active.columns.session_pk)
            .where(sessions.columns.session_revoked_at.is_(None))
            .where(accounts.columns.account_pk == sessions.columns.account_pk)
            .values(session_last_used_at=func.greatest(
                sessions.columns.session_last_used_at, func.statement_timestamp()
            ))
            .returning(
                accounts.columns.account_pk,
                accounts.columns.account_id,
                sessions.columns.session_id,
                sessions.columns.session_created_at,
                sessions.columns.session_last_used_at,
                sessions.columns.session_expires_at,
            )
        )
        result = await self._async_session.execute(command)
        row = result.one_or_none()
        if row is None:
            return None

        account = Account(
            id=row.account_id,
            pk=row.account_pk,
            cryptography=self._identifier_keys,
            async_session=self._async_session,
        )
        session = Session(
            id=row.session_id,
            account_id=row.account_id,
            created_at=row.session_created_at,
            last_used_at=row.session_last_used_at,
            expires_at=row.session_expires_at,
        )
        return account, session

    async def delete(self, account: account_ports.Account) -> None:
        command = (
            delete(accounts)
            .where(accounts.columns.account_id == account.id)
            .where(accounts.columns.account_pk != 0)
        )
        await self._async_session.execute(command)
