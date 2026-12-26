# Authentication code style

Start with the call a reader will see. Keep the owner of each operation clear
and let the object supply the context it already has. Use
[the adapter tests](tests/test_adapters.py) as examples.

```python
account = await accounts.create()
await account.update(username)
await account.passwords.update(password)
assert await account.passwords.verify(password)
```

## Database development

This service is in development. There is no persistent data to preserve.
Edit [init.sql](init.sql) directly as the PostgreSQL schema source of truth.
Keep [SQLAlchemy metadata](server/adapters/tables.py) and tests in sync.
Do not add migration scripts or upgrade paths during this stage. Validate
schema changes against a fresh test schema. Revisit migrations when an
environment needs to retain data across schema changes.

## Model the domain in `server/ports/`

- Group related types in a plural module. Put the singular object before its
  collection, as in [Account and Accounts](server/ports/accounts.py).
- Describe an individual object with a `Protocol`. Declare its public attributes
  first. Use a property for derived state such as `Email.is_verified` and
  async methods for operations that may need I/O.
- Use a plural `ABC` for a collection or a group of related operations.
  Mark required methods with `@abstractmethod`. Only introduce a singular
  type when callers need an object. [Passwords](server/ports/passwords.py)
  exposes behavior without exposing a password record.
- Keep verbs short and specific to their owner. `Accounts.create` returns an
  `Account`, `Accounts.delete` takes an `Account`, and `Passwords.verify` takes
  just the password. Avoid repeating the owner in names like `verify_password`.
- Type parameters and returns. Document supported inputs, missing results and
  errors in the port. Keep SQLAlchemy, settings, hashes and database keys
  out of the public contract. The account's public `id` is a UUID.

## Implement the contract in `server/adapters/`

- Mirror the port's module and class names.
  Callers can import the port for annotations and construct the adapter
  where dependencies are wired, as in [the fixtures](tests/conftest.py).
- Use plain Python classes with explicit, typed `__init__` methods, even for
  objects with few attributes. Keep initialization logic such as decoding
  an [Email](server/adapters/emails.py) address in the constructor. Avoid
  dataclasses and alternate constructors such as `from_row()`.
- Follow [Account](server/adapters/accounts.py) for composition. Pass dependencies
  through constructors. Bind account-scoped collaborators once with the internal
  integer `pk` and the same `AsyncSession`. Keep the explicit commit in
  `Account.save()` so related writes can share a transaction.
- Write SQLAlchemy Core operations in reading order. Build a `query` or
  `command` in parentheses, put chained clauses on separate lines, then
  execute it. Use `result.one()` for a required row or `result.one_or_none()`
  with an early return for a miss. Map row fields to named constructor
  arguments explicitly. Keep this flow visible in the method.
- Reuse tables, views and `schema_functions` from
  [tables.py](server/adapters/tables.py). For versioned username and password
  changes, read the current version with a scalar subquery and call the
  corresponding append function in [init.sql](init.sql).
- Extract shared mechanics behind small, descriptive helpers. In
  [passwords.py](server/adapters/passwords.py), `verify` and `retain` share
  `_verify`, while `Hasher` runs blocking work through `to_thread`.

## Check changes

Compare the port, adapter and tests before extending a contract. Keep
signatures and behavior aligned across layers. Leave unrelated differences
alone.

Test through the port using the existing async fixtures. Show the sequence of
calls and assert observable results, including misses or state changes. Run
`uv run pytest -q` from this directory with the
[PostgreSQL test setup](README.md#postgresql-tests).
