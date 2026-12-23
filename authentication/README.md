# Auth service

This service manages sign-in accounts, credentials and sessions. Applications use the stable account ID to associate their own data with an account.

See the [domain model and account lookup examples](DOMAIN.md) for registration and sign-in.

## Local development

Run these commands from the project root with uv and Python 3.14. If your shell still has a virtual environment active from an earlier project location, deactivate it first.

```sh
uv sync --locked
uv run fastapi dev
```

Open [the sign-in page](http://127.0.0.1:8000/sign-in) or [the API docs](http://127.0.0.1:8000/docs).

The PostgreSQL adapters use the tables, views and functions in [init.sql](init.sql). Configure `AUTH_USERNAME_HMAC_KEY` and `AUTH_EMAIL_HMAC_KEY` in the environment or the ignored local `.env` file. Generate each value independently with `python -c "import secrets; print(secrets.token_hex(32))"` for a new installation. Keep these values stable across restarts and workers. Changing them requires migrating the stored lookup digests.

## PostgreSQL tests

Run `uv run pytest -q` against an existing test database. The test role needs permission to connect and create schemas in that database. Set `TEST_DATABASE_URI` to a `postgresql+asyncpg://` URL to override the local default in [tests/conftest.py](tests/conftest.py).

Each pytest run loads `init.sql` into a unique schema and supplies its own lookup keys. Each test runs in a transaction that rolls back afterward. At teardown, pytest drops only that run's schema.
