[Authentication](../README.md) / Development

# Run the service locally

Use Python 3.14, uv and a running PostgreSQL instance. The examples assume
a POSIX shell in the directory containing [pyproject.toml](../pyproject.toml).
PostgreSQL 18 is the version used to check this guide.

```sh
uv sync --locked
```

If you moved the checkout, deactivate any old virtual environment first.
Choose the test setup to explore the existing workflows without creating
local application keys.

## Run the tests

Use an existing disposable database. The test role needs permission to connect
and create schemas. If you use the default configuration, the fixture connects
as `test_user` with password `test_password` to `test_database` on localhost
port 5432. Otherwise set `TEST_DATABASE_URI` in the shell before running pytest.
Use an async SQLAlchemy URL of the form
`postgresql+asyncpg://USER:PASSWORD@HOST:PORT/DATABASE`. URL-encode reserved
characters in credentials.

```sh
uv run pytest -q
uv run pytest -q tests/test_registration.py tests/test_authentication.py
```

[The fixture](../tests/conftest.py) chooses a unique schema before importing
adapters, loads [init.sql](../init.sql), supplies test keys and drops the schema
at teardown. There is no need to initialize the application schema for tests.
Each test has an outer transaction. Service commits release savepoints inside
that transaction, so these tests cannot demonstrate visibility between two
independent connections.

| When changing… | Read and run |
| --- | --- |
| Enrollment and contact ownership | [Registration tests](../tests/test_registration.py) |
| Login, resume and logout | [Authentication tests](../tests/test_authentication.py) |
| Storage behavior and expiry | [Adapter tests](../tests/test_adapters.py) |
| Provider settings and custom login | [Provider tests](../tests/test_providers.py) |
| Public collection signatures | [Contract tests](../tests/test_contracts.py) |

## Run a service example

This example writes a randomly named account to a **disposable development
database**. It uses a fresh SQLAlchemy session for each operation. The account
remains after logout. Use separate databases for development and tests.

### 1. Initialize PostgreSQL

Using a local PostgreSQL role allowed to create a database, run the following
once. The example assumes the same role can connect over TCP with a password.
Use the appropriate connection options for your installation.

```sh
createdb auth_dev
psql -X -v ON_ERROR_STOP=1 -d auth_dev -f init.sql
```

[init.sql](../init.sql) creates the complete `authentication_schema`. It expects
a fresh schema. During development, update the SQL and [adapter metadata](../server/adapters/tables.py)
together and initialize a fresh disposable database after changes. There are
no migration scripts. Keep the default schema name for this example.

### 2. Configure the example

Set the following values in the environment or in the ignored local `.env`.
Replace the role and password with your local credentials. Use the same
database you initialized above.

```dotenv
DATABASE_DRIVER=postgresql+asyncpg
DATABASE_HOST=localhost
DATABASE_PORT=5432
DATABASE_NAME=auth_dev
DATABASE_ACCOUNT=your_local_role
DATABASE_PASSWORD=your_local_password
```

For a **new** database, generate four independent values and save them privately
in the same environment. The command prints secrets. Run it in a private
terminal and keep its output out of logs and version control.

```sh
uv run python - <<'PY'
import secrets

for name in ("USERNAME", "EMAIL", "PHONE", "CODE"):
    print(f"AUTH_{name}_HMAC_KEY={secrets.token_hex(32)}")
PY
```

[Cryptography](../server/settings.py) requires four distinct keys of at least
32 bytes each. Keep them stable across workers and restarts. Changing a lookup
key invalidates the corresponding lookups. Changing the code key invalidates
outstanding codes. The example explicitly constructs both `Database` and
`Cryptography`. The FastAPI prototype does not perform this wiring.

### 3. Exercise the Python services

Copy this block into the same shell. The generated password and token stay in
memory. The final line should print `Registration, login, resume and logout passed`.

```sh
uv run python - <<'PY'
import asyncio
from secrets import token_urlsafe
from uuid import uuid4

from sqlalchemy import URL
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from server.settings import Cryptography, Database
from server.adapters.accounts import Accounts
from server.services.authentication import Authentication
from server.services.registration import Registration


async def main():
    db = Database()
    keys = Cryptography()
    url = URL.create(
        db.driver, username=db.account, password=db.password.get_secret_value(),
        host=db.host, port=db.port, database=db.name,
    )
    engine = create_async_engine(url, hide_parameters=True)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    username = f"demo-{uuid4().hex}"
    password = token_urlsafe(24)
    try:
        async with sessions() as session:
            registration = Registration(Accounts(keys, session))
            account = await registration.register(username=username, password=password)
            account_id = account.id

        async with sessions() as session:
            auth = Authentication(Accounts(keys, session))
            issued = await auth.login(username=username, password=password)
            assert issued is not None and issued.token is not None
            token = issued.token

        async with sessions() as session:
            auth = Authentication(Accounts(keys, session))
            resumed = await auth.resume(token)
            assert resumed is not None
            owner, current = resumed
            assert owner.id == account_id and current.token is None
            await auth.logout(current)

        async with sessions() as session:
            auth = Authentication(Accounts(keys, session))
            result = await auth.resume(token)
            assert result is None
        print("Registration, login, resume and logout passed")
    finally:
        await engine.dispose()


asyncio.run(main())
PY
```

## Troubleshooting

| Symptom | Check |
| --- | --- |
| PostgreSQL reports that the schema already exists | The initialization script has already run. Use a fresh disposable database for another initialization. |
| A table or function cannot be found | Check the target database and `AUTHENTICATION_SCHEMA`. The adapter reads the schema at import time. |
| Tests pass but the example cannot connect | Tests read `TEST_DATABASE_URI`. The example reads `DATABASE_*` and `AUTH_*`. |
| A registration handle fails on the next request | Use the original trusted client session, the same database and keys, and an unexpired code. |
| The form redirects but no session appears | [The web routes](../server/entrypoint.py) are scaffolding. Use the example above to test a real session. |

Next read [how the layers work together](architecture.md) or [how to verify a contact](services.md#register-a-contact).
