from hashlib import sha256
from secrets import token_hex
from uuid import UUID

from sqlalchemy import insert, literal, select
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.codes import Codes
from server.adapters.emails import Email
from server.adapters.phones import Phone
from server.adapters.tables import open_verifications_view, registrations
from server.ports import codes, emails, phones
from server.ports.registrations import Registrations as RegistrationsPort
from server.settings import Cryptography


def _binding(handle: str, client: str) -> bytes:
    # The handle is always 64 characters, so its boundary is unambiguous.
    return sha256((handle + client).encode("utf-8")).digest()


class Registrations(RegistrationsPort):
    def __init__(self, cryptography: Cryptography, async_session: AsyncSession) -> None:
        self._cryptography = cryptography
        self._async_session = async_session

    async def create(self, contact: emails.Email | phones.Phone, *, client: str) -> str:
        if not client or not isinstance(contact, (Email, Phone)):
            raise ValueError("Expected a client and a pending contact")

        handle = token_hex(32)
        pending = open_verifications_view.columns
        query = (
            select(pending.code_id, literal(_binding(handle, client)))
            .where(pending.identifier_pk == contact.pk)
        )
        command = (
            insert(registrations)
            .from_select(["code_id", "registration_hash"], query)
            .returning(registrations.columns.code_id)
        )
        result = await self._async_session.execute(command)
        if result.one_or_none() is None:
            raise ValueError("No open verification for this contact")
        return handle

    async def read(self, handle: str, *, client: str) -> tuple[UUID, codes.Codes] | None:
        if not client or len(handle) != 64 or not handle.isascii():
            return None

        pending = open_verifications_view.columns
        query = (
            select(open_verifications_view)
            .join(registrations, registrations.columns.code_id == pending.code_id)
            .where(registrations.columns.registration_hash == _binding(handle, client))
        )
        result = await self._async_session.execute(query)
        row = result.one_or_none()
        if row is None:
            return None

        verification = Codes(
            account_pk=row.account_pk,
            identifier_pk=row.identifier_pk,
            provider=row.provider_name,
            cryptography=self._cryptography,
            async_session=self._async_session,
            verification_id=row.code_id,
        )
        return row.account_id, verification
