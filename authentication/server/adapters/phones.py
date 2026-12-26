import builtins
from datetime import datetime
from hmac import digest
from re import fullmatch

import phonenumbers
from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.codes import Codes
from server.adapters.tables import identifiers_view
from server.ports import phones as phone_ports
from server.ports.codes import Codes as CodesPort
from server.settings import Cryptography


def number_hmac(number: str, cryptography: Cryptography) -> bytes:
    if not fullmatch(r"\+[0-9 ()-]{1,40}", number):
        raise ValueError("Expected an international phone number starting with +")
    try:
        parsed = phonenumbers.parse(number)
    except phonenumbers.NumberParseException as exc:
        raise ValueError("Invalid phone number") from exc
    if not phonenumbers.is_valid_number(parsed):
        raise ValueError("Invalid phone number")
    normalized = phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    key = cryptography.phone_hmac_key.get_secret_value()
    return digest(key, normalized.encode("ascii"), "sha256")


class Phone:
    def __init__(
        self,
        pk: int,
        number: bytes,
        created_at: datetime,
        verified_at: datetime | None,
        account_pk: int,
        cryptography: Cryptography,
        async_session: AsyncSession,
    ) -> None:
        self.pk = pk
        self.number = number.decode("utf-8")
        self.created_at = created_at
        self._verified_at = verified_at
        self.codes: CodesPort = Codes(
            account_pk, pk, "phone", cryptography, async_session, on_verified=self._mark_verified
        )

    def _mark_verified(self, verified_at: datetime) -> None:
        self._verified_at = verified_at

    @property
    def verified_at(self) -> datetime | None:
        return self._verified_at

    @property
    def is_verified(self) -> bool:
        return self.verified_at is not None


class Phones(phone_ports.Phones):
    def __init__(self, account_pk: int, cryptography: Cryptography, async_session: AsyncSession) -> None:
        self._account_pk = account_pk
        self._cryptography = cryptography
        self._async_session = async_session

    async def create(self, number: str) -> phone_ports.Phone:
        command = (
            insert(identifiers_view)
            .values(
                account_pk=self._account_pk,
                provider_name="phone",
                identifier_value=number.encode("utf-8"),
                identifier_hmac=number_hmac(number, self._cryptography),
            )
            .returning(identifiers_view)
        )
        result = await self._async_session.execute(command)
        row = result.one()

        return Phone(
            pk=row.identifier_pk,
            number=row.identifier_value,
            created_at=row.identifier_created_at,
            verified_at=row.identifier_verified_at,
            account_pk=self._account_pk,
            cryptography=self._cryptography,
            async_session=self._async_session,
        )

    async def read(self, number: str) -> phone_ports.Phone | None:
        query = (
            select(identifiers_view)
            .where(identifiers_view.columns.account_pk == self._account_pk)
            .where(identifiers_view.columns.provider_name == "phone")
            .where(identifiers_view.columns.identifier_hmac == number_hmac(number, self._cryptography))
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None

        return Phone(
            pk=row.identifier_pk,
            number=row.identifier_value,
            created_at=row.identifier_created_at,
            verified_at=row.identifier_verified_at,
            account_pk=self._account_pk,
            cryptography=self._cryptography,
            async_session=self._async_session,
        )

    async def list(self) -> builtins.list[phone_ports.Phone]:
        query = (
            select(identifiers_view)
            .where(identifiers_view.columns.account_pk == self._account_pk)
            .where(identifiers_view.columns.provider_name == "phone")
            .order_by(identifiers_view.columns.identifier_pk)
        )
        result = await self._async_session.execute(query)
        return [
            Phone(
                pk=row.identifier_pk,
                number=row.identifier_value,
                created_at=row.identifier_created_at,
                verified_at=row.identifier_verified_at,
                account_pk=self._account_pk,
                cryptography=self._cryptography,
                async_session=self._async_session,
            )
            for row in result
        ]

    async def delete(self, phone: phone_ports.Phone) -> None:
        if not isinstance(phone, Phone):
            return

        command = (
            delete(identifiers_view)
            .where(identifiers_view.columns.account_pk == self._account_pk)
            .where(identifiers_view.columns.provider_name == "phone")
            .where(identifiers_view.columns.identifier_pk == phone.pk)
        )
        await self._async_session.execute(command)
