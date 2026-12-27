from collections.abc import Callable
from datetime import datetime
from hashlib import sha256
from hmac import digest
from secrets import randbelow, token_urlsafe
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import providers, schema_functions
from server.ports.codes import Codes as CodesPort, Purpose
from server.settings import Cryptography


def binding_hash(binding: str | None) -> bytes | None:
    if binding is None:
        return None
    return sha256(binding.encode("utf-8")).digest()


class Codes(CodesPort):
    def __init__(
        self,
        account_pk: int,
        identifier_pk: int,
        provider: str,
        cryptography: Cryptography,
        async_session: AsyncSession,
        *,
        on_verified: Callable[[datetime], None] | None = None,
    ) -> None:
        self._account_pk = account_pk
        self._identifier_pk = identifier_pk
        self._provider = provider
        self._cryptography = cryptography
        self._async_session = async_session
        self._on_verified = on_verified

    async def _code_format(self) -> str | None:
        query = (
            select(providers.columns.provider_code_format)
            .where(providers.columns.provider_name == self._provider)
            .where(providers.columns.provider_enabled.is_(True))
        )
        result = await self._async_session.execute(query)
        return result.scalar_one_or_none()

    def _code_hmac(self, code: str, code_format: str, purpose: Purpose) -> bytes:
        key = self._cryptography.code_hmac_key.get_secret_value()
        if code_format == "numeric":
            code = f"{self._provider}:{self._identifier_pk}:{purpose.value}:{code}"
        return digest(key, code.encode("utf-8"), "sha256")

    async def issue(self, *, purpose: Purpose, binding: str | None = None) -> str:
        if not isinstance(purpose, Purpose):
            raise TypeError("Expected a code purpose")
        if binding is not None and (not binding or purpose is not Purpose.VERIFICATION):
            raise ValueError("Only verification codes accept a nonempty binding")
        code_format = await self._code_format()
        if code_format is None:
            raise ValueError("Provider unavailable for codes")
        code_id = uuid4()
        if code_format == "numeric":
            code = f"{randbelow(100_000_000):08d}"
        else:
            code = f"{code_id.hex}.{token_urlsafe(32)}"
        command = (
            select(
                schema_functions.issue_code_function(
                    self._account_pk, self._identifier_pk, self._provider, purpose.value,
                    code_id, self._code_hmac(code, code_format, purpose), binding_hash(binding),
                )
            )
        )
        result = await self._async_session.execute(command)
        if not result.scalar_one():
            raise ValueError("Identifier unavailable for this code")
        return code

    async def verify(self, code: str, *, purpose: Purpose, binding: str | None = None) -> bool:
        if not isinstance(purpose, Purpose):
            raise TypeError("Expected a code purpose")
        if not code.isascii():
            return False
        code_format = await self._code_format()
        if code_format is None:
            return False
        code_id = None
        if code_format == "token":
            identifier, _, secret = code.partition(".")
            if not secret:
                return False
            try:
                code_id = UUID(hex=identifier)
            except ValueError:
                return False

        command = (
            select(
                schema_functions.verify_code_function(
                    self._account_pk, self._identifier_pk, self._provider, purpose.value,
                    code_id, self._code_hmac(code, code_format, purpose), binding_hash(binding),
                )
            )
        )
        result = await self._async_session.execute(command)
        accepted_at = result.scalar_one()
        if accepted_at is None:
            return False

        if purpose is Purpose.VERIFICATION and self._on_verified is not None:
            self._on_verified(accepted_at)
        return True
