import argparse
import asyncio
from uuid import UUID

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from application.bootstrap import DEMO_PASSWORD, initialize, seed
from authorization.public import Access
from authorization.server.adapters.roles import Roles
from organizations.server.adapters.organizations import Organizations
from organizations.server.services.administration import Administration
from server.adapters.accounts import Accounts
from server.services.authentication import Authentication
from server.settings import Settings


async def main() -> None:
    parser = argparse.ArgumentParser(description="Local operator commands")
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("demo", help="Initialize a new local database with synthetic accounts")
    for command in ("enable", "disable"):
        operator = commands.add_parser(command, help=f"{command.title()} an account across all organizations")
        operator.add_argument("account_id", type=UUID)
    create = commands.add_parser("create", help="Provision an organization for a registered username")
    create.add_argument("organization")
    create.add_argument("username")
    create.add_argument("name")
    create.add_argument("email")
    args = parser.parse_args()
    settings = Settings()
    if settings.database.name != "dev_database":
        parser.error("Operator commands require dev_database.")
    engine = create_async_engine(settings.database.url, hide_parameters=True)
    try:
        if args.operation == "demo":
            if await initialize(engine):
                await seed(engine, settings)
            print(f"Local demo usernames: gonzalo / marcus / eric. Password: {DEMO_PASSWORD}")
            return
        sessions = async_sessionmaker(engine, expire_on_commit=False)
        async with sessions() as session:
            accounts = Accounts(settings.cryptography, session)
            if args.operation in {"enable", "disable"}:
                if not await Authentication(accounts).set_enabled(args.account_id, enabled=args.operation == "enable"):
                    parser.error("Unknown account ID.")
                print(f"Account {args.account_id} {args.operation}d.")
                return
            account = await accounts.read(username=args.username)
            if account is None:
                parser.error("Unknown username. Register first.")
            actor = account.id
        async with sessions() as session:
            service = Administration(Organizations(session), Access(Roles()))
            print(await service.create(args.organization, actor, args.name, args.email))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
