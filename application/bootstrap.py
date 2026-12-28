"""Only the local launcher and disposable browser suite call these helpers."""
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from authorization.public import Access
from authorization.server.adapters.roles import Roles
from organizations.server.adapters.organizations import Organizations
from organizations.server.services.administration import Administration
from server.adapters.accounts import Accounts
from server.settings import Settings

ROOT = Path(__file__).resolve().parents[1]
DEMO_PASSWORD = "password"
PEOPLE = [
    ("gonzalo", "Gonzalo Bennett", "Owner"),
    ("marcus", "Marcus Chen", "Admin"),
    ("eric", "Eric Reyes", "Member"),
    ("ethan", "Ethan Brooks", "Member"),
    ("aisha", "Aisha Patel", "Auditor"),
    ("lucas", "Lucas Silva", "Member"),
    ("nina", "Nina Park", "Admin"),
    ("theo", "Theo Wallace", "Member"),
    ("maya", "Maya Wilson", "Member"),
    ("lena", "Lena Fischer", "Auditor"),
    ("rafael", "Rafael Cruz", "Member"),
    ("isla", "Isla Moore", "Member"),
]


async def initialize(engine: AsyncEngine) -> bool:
    """Initialize missing schemas only. Never replace data when starting the app."""
    created = False
    async with engine.connect() as connection:
        raw = await connection.get_raw_connection()
        for service in ("authentication", "authorization", "organizations"):
            query = (
                select(func.to_regnamespace(f"{service}_schema").is_not(None))
            )
            result = await connection.execute(query)
            if result.scalar_one():
                continue
            await connection.rollback()
            sql = (ROOT / service / "init.sql").read_text()
            await raw.driver_connection.execute(sql)
            if service == "organizations":
                created = True
    return created


async def register(session: AsyncSession, settings: Settings, username: str) -> UUID:
    accounts = Accounts(settings.cryptography, session)
    existing = await accounts.read(username=username)
    if existing is not None:
        raise RuntimeError(f"Demo username already exists: {username}. Refusing to grant access.")
    # Provision synthetic demo fixtures only. Public registration enforces its own policy.
    account = await accounts.create()
    await account.passwords.update(DEMO_PASSWORD)
    await account.update(username)
    await account.save()
    return account.id


async def seed(engine: AsyncEngine, settings: Settings) -> None:
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    ids: dict[str, UUID] = {}
    for username, _, _ in PEOPLE:
        async with sessions() as session:
            ids[username] = await register(session, settings, username)
    async with sessions() as session:
        organizations = Organizations(session)
        organization = await organizations.create("Juniper Studio")
        for position, (username, name, role) in enumerate(PEOPLE):
            member = await organization.members.add(
                ids[username], name, f"{name.split()[0].lower()}@juniper.example", role,
                joined_at=datetime.now(UTC) - timedelta(days=182 - 15 * position),
            )
            if username in ("ethan", "isla"):
                await member.suspend()
        await organization.entries.append(ids["gonzalo"], PEOPLE[0][1], "Created demo organization", organization.name)
        await organization.save()

        admin = Administration(organizations, Access(Roles()))
        await admin.create("Cedar Works", ids["gonzalo"], PEOPLE[0][1], "gonzalo@cedar.example")
