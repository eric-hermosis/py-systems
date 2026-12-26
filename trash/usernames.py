import hmac

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from server.adapters.tables import current_usernames_view as current, schema_functions
from server.ports.services import Conflict 

def username_digest(username: str, key: bytes) -> bytes:
    return hmac.digest(key, username.encode(), "sha256")

class Usernames:
    def __init__(self, account_pk: int, session: AsyncSession, key: bytes) -> None:
        self._pk = account_pk
        self._session = session
        self._key = key

    async def set(self, username: str) -> None:
        if not username.strip() or "@" in username:
            raise ValueError("Usernames must be nonempty and cannot contain @")
        version = await self._session.scalar(
            select(current.columns.username_version).where(current.columns.account_pk == self._pk)
        )
        digest = username_digest(username, self._key)
        try:
            await self._session.execute(
                select(schema_functions.append_username_function(self._pk, version or 0, digest))
            )
        except IntegrityError as error:
            if error.orig.sqlstate == "23505":
                raise Conflict("Username already taken") from error
            raise
