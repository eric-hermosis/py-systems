from collections.abc import Callable, Mapping
from hmac import digest
from uuid import UUID, uuid4

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.selectable import ScalarSelect

from server.adapters.codes import Codes, binding_hash
from server.adapters.emails import Emails, address_hmac
from server.adapters.passwords import Passwords
from server.adapters.phones import Phones, number_hmac
from server.adapters.sessions import Sessions, active_token
from server.adapters.tables import (
    accounts,
    active_sessions_view,
    identifiers_view,
    login_identifiers_view,
    open_verifications_view,
    schema_functions,
)
from server.ports import accounts as account_ports
from server.ports.codes import Purpose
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

    async def verify(self, code: str, *, binding: str) -> bool:
        pending = open_verifications_view.columns
        query = (
            select(pending.identifier_pk, pending.provider_name)
            .where(pending.account_pk == self.pk)
            .where(pending.code_binding_hash == binding_hash(binding))
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return False

        codes = Codes(
            account_pk=self.pk,
            identifier_pk=row.identifier_pk,
            provider=row.provider_name,
            cryptography=self._identifier_keys,
            async_session=self._async_session,
        )
        return await codes.verify(code, purpose=Purpose.VERIFICATION, binding=binding)

    async def update(self, username: str) -> None:
        hmac = _username_hmac(username, self._identifier_keys)
        current_version = (
            select(login_identifiers_view.columns.identifier_version)
            .where(login_identifiers_view.columns.account_pk == self.pk)
            .where(login_identifiers_view.columns.provider_name == "username")
            .scalar_subquery()
        )

        command = (
            select(schema_functions.append_username_function(
                self.pk, func.coalesce(current_version, 0), hmac
            ))
        )
        try:
            await self._async_session.execute(command)
        except IntegrityError as exc:
            if getattr(exc.orig.__cause__, "constraint_name", None) == "identifier_owner_index":
                raise account_ports.UsernameTaken from None
            raise

    async def disable(self) -> None:
        command = (
            update(accounts)
            .where(accounts.columns.account_pk == self.pk)
            .where(accounts.columns.account_pk != 0)
            .where(accounts.columns.account_disabled_at.is_(None))
            .values(account_disabled_at=func.statement_timestamp())
        )
        await self._async_session.execute(command)
        await self.sessions.revoke_all()

    async def enable(self) -> None:
        command = (
            update(accounts)
            .where(accounts.columns.account_pk == self.pk)
            .where(accounts.columns.account_pk != 0)
            .values(account_disabled_at=None)
        )
        await self._async_session.execute(command)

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
        reserved = {"id", "session", "verification", "username", "email", "phone", "password", "code", "self"}
        if self._password_lookups.keys() & reserved:
            raise ValueError("A password lookup cannot replace a built-in keyword")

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

    def _login_pk(self, provider: str, value: str) -> ScalarSelect[int]:
        if not isinstance(value, str):
            raise TypeError("Expected a login identifier as a string")
        match provider:
            case "username":
                key = _username_hmac(value, self._identifier_keys)
            case "email":
                key = address_hmac(value, self._identifier_keys)
            case "phone":
                key = number_hmac(value, self._identifier_keys)
            case _ if provider in self._password_lookups:
                key = self._password_lookups[provider](value)
            case _:
                raise TypeError("Expected a supported login identifier")

        current = login_identifiers_view.columns
        return (
            select(current.account_pk)
            .where(current.account_disabled_at.is_(None))
            .where(current.provider_enabled.is_(True))
            .where(current.provider_name == provider)
            .where(current.identifier_hmac == key)
            .scalar_subquery()
        )

    async def read(self, *args: UUID, **lookup: UUID | str) -> account_ports.Account | None:
        if len(args) + len(lookup) != 1:
            raise TypeError("Expected one account lookup")
        if args:
            lookup["id"] = args[0]

        provider, value = next(iter(lookup.items()))
        match provider, value:
            case "id", UUID():
                query = (
                    select(accounts.columns.account_pk, accounts.columns.account_id)
                    .where(accounts.columns.account_id == value)
                )
            case "session", str():
                active = active_token(value)
                if active is None:
                    return None

                query = (
                    select(active_sessions_view.columns.account_pk, active_sessions_view.columns.account_id)
                    .where(active)
                )
            case "verification", str():
                pending = open_verifications_view.columns
                query = (
                    select(pending.account_pk, pending.account_id)
                    .where(pending.code_binding_hash == binding_hash(value))
                )
            case _, str():
                query = (
                    select(accounts.columns.account_pk, accounts.columns.account_id)
                    .where(accounts.columns.account_pk == self._login_pk(provider, value))
                )
            case _:
                raise TypeError("Expected an account UUID or a string lookup")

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

    async def for_password(self, **identifier: str) -> account_ports.Account:
        if len(identifier) != 1:
            raise TypeError("Expected one login identifier")
        provider, value = next(iter(identifier.items()))
        try:
            candidate = func.coalesce(self._login_pk(provider, value), 0)
        except ValueError:
            candidate = 0

        query = (
            select(accounts.columns.account_pk, accounts.columns.account_id)
            .where(accounts.columns.account_pk == candidate)
        )
        result = await self._async_session.execute(query)
        row = result.one()

        return Account(
            id=row.account_id,
            pk=row.account_pk,
            cryptography=self._identifier_keys,
            async_session=self._async_session,
        )

    async def delete(self, account: account_ports.Account) -> None:
        command = (
            delete(accounts)
            .where(accounts.columns.account_id == account.id)
            .where(accounts.columns.account_pk != 0)
        )
        await self._async_session.execute(command)
