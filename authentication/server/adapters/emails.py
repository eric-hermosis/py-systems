from datetime import datetime
from hmac import digest
from typing import Optional

from email_validator import validate_email
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import emails
from server.settings import Cryptography

class Email:
    pk: int
    address: str
    created_at: datetime
    verified_at: datetime | None

    def __init__(self, pk: int, address: bytes, created_at: datetime, verified_at: datetime | None) -> None:
        self.pk = pk
        self.address = address.decode("utf-8")
        self.created_at = created_at
        self.verified_at = verified_at

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None


class Emails:
    def __init__(self, account_pk: int, cryptography: Cryptography, async_session: AsyncSession) -> None:
        self._account_pk = account_pk
        self._cryptography = cryptography
        self._async_session = async_session

    def _address_hmac(self, address: str) -> bytes:
        normalized = validate_email(address, check_deliverability=False).normalized
        key = self._cryptography.email_hmac_key.get_secret_value()
        return digest(key, normalized.encode("utf-8"), "sha256")

    async def create(self, address: str) -> Email:
        command = (
            insert(emails)
            .values(
                account_pk=self._account_pk,
                email_address=address.encode("utf-8"),
                email_hmac=self._address_hmac(address),
            )
            .returning(emails)
        )
        result = await self._async_session.execute(command)
        row = result.one()

        return Email(
            pk=row.email_pk,
            address=row.email_address,
            created_at=row.email_created_at,
            verified_at=row.email_verified_at,
        )

    async def read(self, address: str) -> Optional[Email]:
        query = (
            select(emails)
                .where(emails.c.account_pk == self._account_pk)
                .where(emails.c.email_hmac == self._address_hmac(address))
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()

        if row is None:
            return None

        return Email(
            pk=row.email_pk,
            address=row.email_address,
            created_at=row.email_created_at,
            verified_at=row.email_verified_at,
        )

    async def list(self) -> list[Email]:
        query = (
            select(emails)
                .where(emails.c.account_pk == self._account_pk)
                .order_by(emails.c.email_pk)
        )
        result = await self._async_session.execute(query)
        return [
            Email(
                pk=row.email_pk,
                address=row.email_address,
                created_at=row.email_created_at,
                verified_at=row.email_verified_at,
            )
            for row in result
        ]

    async def delete(self, email: Email) -> None:
        command = (
            delete(emails)
                .where(emails.c.account_pk == self._account_pk)
                .where(emails.c.email_pk == email.pk)
        )
        await self._async_session.execute(command)