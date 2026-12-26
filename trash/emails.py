import hmac
from dataclasses import dataclass

from email_validator import validate_email
from sqlalchemy import delete, insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import emails
from server.ports.emails import Email as EmailPort, Emails as EmailsPort
from server.ports.services import Conflict


def email_digest(address: str, key: bytes) -> bytes:
    normalized = validate_email(address, check_deliverability=False).normalized
    return hmac.digest(key, normalized.encode(), "sha256")


@dataclass
class Email:
    pk: int
    address: str
    verified: bool


class Emails(EmailsPort):
    def __init__(self, account_pk: int, session: AsyncSession, key: bytes) -> None:
        self._pk = account_pk
        self._session = session
        self._key = key

    async def create(self, address: str) -> Email:
        command = (
            insert(emails)
            .values(
                account_pk=self._pk,
                email_address=address.encode(),
                email_hmac=email_digest(address, self._key),
            )
            .returning(emails.columns.email_pk)
        )
        try:
            pk = (await self._session.execute(command)).scalar_one()
        except IntegrityError as error:
            if error.orig.sqlstate == "23505":
                raise Conflict("Email already taken") from error
            raise
        return Email(pk, address, False)

    async def list(self) -> list[Email]:
        rows = await self._session.execute(
            select(emails.columns.email_pk, emails.columns.email_address, emails.columns.email_verified_at)
            .where(emails.columns.account_pk == self._pk)
            .order_by(emails.columns.email_pk)
        )
        return [Email(pk, address.decode(), verified_at is not None) for pk, address, verified_at in rows]

    async def delete(self, email: EmailPort) -> None:
        await self._session.execute(
            delete(emails).where(
                emails.columns.account_pk == self._pk,
                emails.columns.email_hmac == email_digest(email.address, self._key),
            )
        )
