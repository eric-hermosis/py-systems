import hmac
from uuid import UUID, uuid4
from email_validator import EmailNotValidError
from typing import Optional
from sqlalchemy import ColumnElement, delete, func, insert, select, true
from sqlalchemy.ext.asyncio import AsyncSession 
from server.adapters.tables import (
    accounts,
    current_usernames_view,
    schema_functions,
)
from server.settings import IdentifierKeys 
from server.adapters.passwords import Passwords

class Account: 
    id: UUID 
    passwords: Passwords

    def __init__(self, id: UUID, pk: int, keys: IdentifierKeys, async_session: AsyncSession) -> None: 
        self.id = id 
        self.pk = pk
        self.passwords = Passwords(pk, async_session)
        self._async_session = async_session
        self._identifier_keys = keys

    async def update(self, username: str) -> None:  
        key = self._identifier_keys.username_hmac_key.get_secret_value()
        digest = hmac.digest(key, username.encode("utf-8"), "sha256")
        current_version = (
            select(current_usernames_view.c.username_version)
                .where(current_usernames_view.c.account_pk == self.pk)
                .scalar_subquery()
        )

        await self._async_session.execute(
            select(schema_functions.append_username_function(
                self.pk, func.coalesce(current_version, 0), digest
            ))
        )

    async def save(self) -> None:
        await self._async_session.commit()

class Accounts:

    def __init__(self, keys: IdentifierKeys, async_session: AsyncSession) -> None:
        self._async_session = async_session
        self._identifier_keys = keys
 
    async def create(self) -> Account:
        account_id = uuid4()
        command = (
            insert(accounts)
                .values(account_id=account_id)
                .returning(
                    accounts.c.account_pk,
                    accounts.c.account_id,
            )
        )

        result = await self._async_session.execute(command)
        row = result.one()

        return Account( 
            id=row.account_id,
            pk=row.account_pk,
            keys=self._identifier_keys,
            async_session=self._async_session
        )

    async def read(self, id: UUID) -> Optional[Account]:
        query = (
            select(accounts.c.account_pk, accounts.c.account_id)
                .where(accounts.c.account_id == id)
        )
        
        result = await self._async_session.execute(query)

        row = result.one_or_none()

        if row is None:
            return None

        return Account(
            id=row.account_id,
            pk=row.account_pk, 
            keys=self._identifier_keys,
            async_session=self._async_session
        )

    async def delete(self, account: Account):
        command = (
            delete(accounts)
                .where(accounts.c.account_pk == account.pk)
        )
        await self._async_session.execute(command)
