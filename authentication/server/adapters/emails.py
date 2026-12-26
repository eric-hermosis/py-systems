import builtins
from datetime import datetime
from hmac import digest

from email_validator import validate_email
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.codes import Codes
from server.adapters.tables import identifiers_view
from server.ports import emails as email_ports
from server.ports.codes import Codes as CodesPort
from server.settings import Cryptography


def address_hmac(address: str, cryptography: Cryptography) -> bytes:
    normalized = validate_email(address, check_deliverability=False).normalized
    key = cryptography.email_hmac_key.get_secret_value()
    return digest(key, normalized.encode("utf-8"), "sha256")


class Email:
    def __init__(
        self,
        pk: int,
        address: bytes,
        created_at: datetime,
        verified_at: datetime | None,
        account_pk: int,
        cryptography: Cryptography,
        async_session: AsyncSession,
    ) -> None:
        self.pk = pk
        self.address = address.decode("utf-8")
        self.created_at = created_at
        self._verified_at = verified_at
        self.codes: CodesPort = Codes(
            account_pk, pk, "email", cryptography, async_session, on_verified=self._mark_verified
        )

    def _mark_verified(self, verified_at: datetime) -> None:
        self._verified_at = verified_at

    @property
    def verified_at(self) -> datetime | None:
        return self._verified_at

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None


class Emails(email_ports.Emails):
    def __init__(self, account_pk: int, cryptography: Cryptography, async_session: AsyncSession) -> None:
        self._account_pk = account_pk
        self._cryptography = cryptography
        self._async_session = async_session

    async def create(self, address: str) -> email_ports.Email:
        command = (
            insert(identifiers_view)
            .values(
                account_pk=self._account_pk,
                provider_name="email",
                identifier_value=address.encode("utf-8"),
                identifier_hmac=address_hmac(address, self._cryptography),
            )
            .returning(identifiers_view)
        )
        result = await self._async_session.execute(command)
        row = result.one()

        return Email(
            pk=row.identifier_pk,
            address=row.identifier_value,
            created_at=row.identifier_created_at,
            verified_at=row.identifier_verified_at,
            account_pk=self._account_pk,
            cryptography=self._cryptography,
            async_session=self._async_session,
        )

    async def read(self, address: str) -> email_ports.Email | None:
        query = (
            select(identifiers_view)
            .where(identifiers_view.columns.account_pk == self._account_pk)
            .where(identifiers_view.columns.provider_name == "email")
            .where(identifiers_view.columns.identifier_hmac == address_hmac(address, self._cryptography))
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None

        return Email(
            pk=row.identifier_pk,
            address=row.identifier_value,
            created_at=row.identifier_created_at,
            verified_at=row.identifier_verified_at,
            account_pk=self._account_pk,
            cryptography=self._cryptography,
            async_session=self._async_session,
        )

    async def list(self) -> builtins.list[email_ports.Email]:
        query = (
            select(identifiers_view)
            .where(identifiers_view.columns.account_pk == self._account_pk)
            .where(identifiers_view.columns.provider_name == "email")
            .order_by(identifiers_view.columns.identifier_pk)
        )
        result = await self._async_session.execute(query)
        return [
            Email(
                pk=row.identifier_pk,
                address=row.identifier_value,
                created_at=row.identifier_created_at,
                verified_at=row.identifier_verified_at,
                account_pk=self._account_pk,
                cryptography=self._cryptography,
                async_session=self._async_session,
            )
            for row in result
        ]

    async def delete(self, email: email_ports.Email) -> None:
        if not isinstance(email, Email):
            return

        command = (
            delete(identifiers_view)
            .where(identifiers_view.columns.account_pk == self._account_pk)
            .where(identifiers_view.columns.provider_name == "email")
            .where(identifiers_view.columns.identifier_pk == email.pk)
        )
        await self._async_session.execute(command)
