# Repository coding specification

Use one repository-level `web/` for the browser application. Keep the
server-rendered authentication forms in `authentication/server/templates/`.
The following backend rules apply to every service, including new ones.
Read the [architecture](PROPOSAL.md) and the service's own instructions.
Use [authentication](authentication/AGENTS.md) as the reference implementation.
Follow the explicit rules below even where older examples omit an annotation
or inline a statement.

## Design from the caller inward

Start with a typed test that shows how a caller uses the port. Keep the
operation on the object that already knows its owner.

```python
async def test_update(accounts: Accounts) -> None:
    account = await accounts.create()
    await account.update("alice")
    await account.save()

    found = await accounts.read(username="alice")
    assert found is not None
    assert found.id == account.id
```

Every service uses **ports and adapters** and models its writes through
aggregate roots. Keep the service dependency graph acyclic. Call another
service through its public interface. Never import its adapters, access its
tables or pass a live aggregate or database session across service boundaries.

| Location within a service | What belongs there |
| --- | --- |
| `server/ports/` | Domain contracts, aggregate operations, collection interfaces and domain errors. |
| `server/services/` | Use cases, authorization checks, sequencing and the decision to save. Depend on ports. Keep FastAPI and SQLAlchemy out. |
| `server/adapters/` | Plain Python implementations of the ports, SQLAlchemy Core statements and persistence details. |
| `server/adapters/tables.py` | Schema-bound metadata, tables, views and SQL function namespace. |
| `server/controllers/` | Transport validation, dependency wiring and mapping service outcomes to responses. |
| `server/settings.py` | Typed configuration, including the service schema name. |
| `init.sql`, `tests/` | PostgreSQL schema source and executable contract examples. |

## Python contracts and naming

- Annotate every parameter except implicit `self` and `cls`. Give **every**
  function and method a trailing `-> ReturnType`, including constructors,
  helpers, properties, callbacks, fixtures and tests. Use `-> None` for
  procedures, `-> T | None` for optional results and `-> AsyncIterator[T]`
  for async generator fixtures. Type public attributes and collaborators.
- Use plural snake_case modules and PascalCase classes. Mirror module and
  class names between ports and adapters. In `accounts.py`, place `Account`
  before `Accounts`. Alias the port module, e.g. `account_ports`, when names
  overlap. Annotate callers with the port.
- Use a singular `Protocol` with public attributes first, properties for
  derived state and async methods for I/O. Use a plural `ABC` with
  `@abstractmethod` for collections and operation groups. Omit a singular
  type if callers only need behavior, as in [Passwords](authentication/server/ports/passwords.py).
- Name operations for their owner, e.g. `accounts.read(id=...)`,
  `accounts.delete(account)` and `account.passwords.verify(password)`.
  Document supported lookups, misses, errors and persistence effects in the
  port. Keep database keys, sessions, hashes and settings out of its API.
- Implement roots, child entities and collaborators as **ordinary Python
  classes with explicit typed `__init__(...) -> None` methods**. Do not use
  dataclasses, generated constructors, ORM entities or Pydantic models for
  aggregate objects. Use Pydantic at transport and configuration boundaries.
  Initialize and decode values in the constructor. Avoid `from_row()`,
  automatic row unpacking and generic repository base classes.

## Aggregate lifetime and commit ownership

Follow [Account and Accounts](authentication/server/adapters/accounts.py).
The request dependency or trusted caller opens an `AsyncSession` for one
independent workflow and injects it into the collection. On both create and
read, the collection passes that same session to the root. The root stores
it as `self._async_session` and constructs its child collaborators once with
the same session and the owner's internal key. Scope child operations to
that owner. Never accept a replacement owner key from a client.

Declare `async def save(self) -> None` on the root port. Implement it on
the concrete root exactly as follows.

```python
async def save(self) -> None:
    await self._async_session.commit()
```

The application service explicitly calls `await root.save()` when the
outcome must persist. A rejected operation can still record an attempt.
Creation, deletion and child methods stage changes in the shared transaction.
Do not commit aggregate writes in collections, children, controllers,
middleware or a separate unit of work. A commit persists **everything**
pending in that session. Keep unrelated work in separate sessions. The
session owner closes or rolls back unfinished work on exit, including
exceptions and cancellation. Keep independent infrastructure transactions
such as authentication throttles separate from aggregate writes.

## SQLAlchemy Core adapters

Follow [Emails](authentication/server/adapters/emails.py). Build each complete
statement first. Use `query` for reads and `command` for writes, including a
`select` that invokes a mutation function. Parenthesize the statement, put
each chained clause on its own line and execute the variable separately.
Never build a statement inside `execute(...)`. These two method examples
show the ID lookup and create paths of an account collection. Preserve the
full port signature when supporting multiple lookup types.

```python
async def _read_by_id(self, id: UUID) -> account_ports.Account | None:
    query = (
        select(accounts.columns.account_pk, accounts.columns.account_id)
        .where(accounts.columns.account_id == id)
    )
    result = await self._async_session.execute(query)
    row = result.one_or_none()
    if row is None:
        return None

    return Account(
        id=row.account_id,
        pk=row.account_pk,
        cryptography=self._identifier_keys,
        async_session=self._async_session,
    )
```

```python
async def create(self) -> account_ports.Account:
    command = (
        insert(accounts)
        .values(account_id=uuid4())
        .returning(accounts.columns.account_pk, accounts.columns.account_id)
    )
    result = await self._async_session.execute(command)
    row = result.one()

    return Account(
        id=row.account_id,
        pk=row.account_pk,
        cryptography=self._identifier_keys,
        async_session=self._async_session,
    )
```

- Use `.one()` for one required row, `.one_or_none()` with an early return
  for a possible miss, and `.scalar_one()` for a required scalar. Map fields
  explicitly to named constructor arguments such as `id=row.account_id`,
  `pk=row.account_pk` and `async_session=self._async_session`.
- Reuse `tables.py` definitions and `.columns`. Bind values through Core.
  Name intermediate expressions such as a current-version scalar subquery.
  Call schema functions through `schema_functions`. Translate only known
  constraint failures to domain errors and re-raise unexpected failures.

## PostgreSQL schema conventions

During development edit the service's `init.sql` directly. Do not generate
migrations, upgrade paths or schemas from ORM metadata. Update
[Core metadata](authentication/server/adapters/tables.py) and tests in the
same change. Reconsider migrations when data must survive schema changes.

Follow [authentication/init.sql](authentication/init.sql). Use uppercase SQL
keywords, lowercase unquoted snake_case identifiers, four-space indentation
and one column or table constraint per line. Wrap initialization in
`BEGIN` and `COMMIT`. Create `<service>_schema`, revoke schema access from
`PUBLIC` and set `SET LOCAL search_path = <service>_schema, pg_catalog`.

| Object | Naming and design |
| --- | --- |
| Schema setting | `<SERVICE>_SCHEMA` overrides the default `<service>_schema`. Validate the identifier before binding `SCHEMA`. |
| Tables | Plural noun with `_table`, e.g. `accounts_table`. Use `accounts` for the Python table variable. |
| Entity columns | Singular owner prefix, e.g. `account_created_at`, `password_version`. Use `timestamptz` for instants and `_at` for timestamp names. |
| Internal and public keys | Use `<entity>_pk` with integer or bigint `GENERATED ALWAYS AS IDENTITY` for internal surrogate keys. Expose `<entity>_id uuid NOT NULL UNIQUE` as `id: UUID` for publicly identified entities. Natural keys suit catalogs and technical state. |
| Relationships | Reuse the referenced key name and SQL type, e.g. `account_pk`. Use foreign keys within a service and cascade deletes only for owned state. Reference other services by public ID. |
| Views and indexes | Name the purpose, e.g. `active_sessions_view`, `sessions_by_account_index`. Use `_view` and `_index` suffixes. Keep view names in Python. |
| Functions | Use a verb and `_function`, e.g. `append_password_function`. Distinguish parameters with `target_`, `expected_` and `new_` where applicable. |

Enforce invariants under concurrent writes in PostgreSQL. Use explicit
nullability, checks, uniqueness, partial indexes and guarded transitions
where needed. For versioned append operations, check the expected version
and append atomically. Mirror column types, defaults, keys, constraints,
indexes and view projections in `tables.py`. Bind `MetaData(schema=SCHEMA)`
and `schema_functions = getattr(func, SCHEMA)`.

## Development tests

Use pytest, pytest-asyncio, SQLAlchemy async and real PostgreSQL. Follow
[the fixtures](authentication/tests/conftest.py) and
[test setup](authentication/docs/development.md#run-the-tests).

1. Use `TEST_DATABASE_URI` for a dedicated testing database. Generate a
   fresh `test_<uuid4 hex>` schema per service per pytest session or worker.
   Set the service schema environment variable **before** importing settings,
   tables or adapters. Schema names bind at import time.
2. Use a session-scoped async engine fixture with `NullPool` and the generated
   schema as the connection search path. Execute the complete `init.sql`
   through the raw asyncpg connection, replacing only the service schema
   placeholder with the generated name.
3. For each adapter or service test, open a connection and an outer
   transaction. Bind `async_sessionmaker` to that connection with
   `expire_on_commit=False` and `join_transaction_mode="create_savepoint"`.
   This exercises the real root `save()` while preserving test isolation.
   Close the session and roll back the outer transaction in teardown.
4. HTTP and concurrency tests using independent connections can commit
   outside that rollback. Use unique fixture data or isolated schemas and
   check committed effects from a separate connection.
5. In fixture teardown, drop **only the generated test schema** with
   `DropSchema(TEST_SCHEMA, cascade=True)` in an engine transaction. Dispose
   the engine in an outer `finally`. Never drop the database or a configured
   application schema.

Compare [port signatures](authentication/tests/test_contracts.py) and
[test behavior through the port](authentication/tests/test_adapters.py).
Cover misses, ownership, successful writes, rejected outcomes, rollback and
relevant concurrency cases. Test use cases without FastAPI and test HTTP
separately through the application. Run `uv run pytest -q` from the affected
service directory with its test database configured. Report checks actually
run and any missing prerequisites.
