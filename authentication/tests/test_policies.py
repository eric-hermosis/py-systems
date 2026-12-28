from asyncio import gather, sleep
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker

from server.adapters.challenges import Challenges as PostgresChallenges
from server.adapters.limits import Limits as PostgresLimits
from server.ports.challenges import Challenges
from server.ports.limits import Action, Limits, RateLimited
from server.settings import API, Cryptography, Database, RateLimits, Settings


async def test_shared_attempts_are_atomic(engine: AsyncEngine, keys: Cryptography):
    sessions = async_sessionmaker(engine)
    policy = RateLimits(login=3, window_seconds=15)
    limits: Limits = PostgresLimits(sessions, keys, policy)
    name = uuid4().hex

    async def attempt() -> bool:
        try:
            await limits.check(Action.LOGIN, name)
        except RateLimited as rejection:
            assert 1 <= rejection.retry_after <= 15
            return False
        return True

    results = await gather(*(attempt() for _ in range(8)))
    assert sum(results) == 3
    await limits.check(Action.REGISTRATION, name)
    await limits.check(Action.LOGIN, name.upper() + "-other")


async def test_limit_expires(engine: AsyncEngine, keys: Cryptography):
    policy = RateLimits(registration=1, window_seconds=1)
    limits: Limits = PostgresLimits(async_sessionmaker(engine), keys, policy)
    name = uuid4().hex
    await limits.check(Action.REGISTRATION, name)
    with pytest.raises(RateLimited):
        await limits.check(Action.REGISTRATION, name)
    await sleep(1.05)
    await limits.check(Action.REGISTRATION, name)


async def test_challenges_are_bound_and_consumed_once(engine: AsyncEngine):
    challenges: Challenges = PostgresChallenges(async_sessionmaker(engine))
    context = uuid4().hex
    expires = datetime.now(UTC) + timedelta(minutes=1)
    token = await challenges.create(context, expires)
    assert await challenges.create(context, expires) == token
    assert await challenges.read(context) == token
    assert await challenges.read(uuid4().hex) is None
    results = await gather(challenges.delete(context), challenges.delete(context))
    assert sum(results) == 1
    assert await challenges.read(context) is None
    await challenges.create(context, datetime.now(UTC) - timedelta(minutes=1))
    assert await challenges.read(context) is None
    assert not await challenges.delete(context)


@pytest.mark.parametrize("origin", ["http://example.test", "https://example.test/auth", "https://user:pw@example.test"])
def test_invalid_origins_are_rejected(origin: str):
    with pytest.raises(ValidationError):
        API(origin=origin)


def test_settings_validate_keys_and_keep_passwords_private(keys: Cryptography):
    password = "private:@/#%?secret"
    database = Database(account="name@example.test", name="auth", password=password)
    settings = Settings(database=database, cryptography=keys)
    assert settings.database.url.username == "name@example.test"
    assert settings.database.url.password == password
    assert password not in repr(settings)
    assert password not in repr(database.url)

    with pytest.raises(ValidationError) as error:
        Cryptography(**{**keys.model_dump(), "email_hmac_key": keys.username_hmac_key})
    assert "u" * 32 not in str(error.value)
