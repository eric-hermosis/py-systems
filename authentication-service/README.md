# Auth service

This service manages sign-in accounts, credentials and sessions. Applications use the stable account ID to associate their own data with an account.

Start with the [proposed domain model](DOMAIN.md). The [roadmap](ROADMAP.md) covers how to validate the model and implement it with FastAPI and PostgreSQL.

## Local development

Run these commands from the project root with uv and Python 3.14. If your shell still has a virtual environment active from an earlier project location, deactivate it first.

```sh
uv sync --locked
uv run fastapi dev
```

Open [the sign-in page](http://127.0.0.1:8000/sign-in) or [the API docs](http://127.0.0.1:8000/docs).

## PostgreSQL tests

Run `uv run pytest -q` against an existing test database. The test role needs permission to connect and create schemas in that database. Set `TEST_DATABASE_URI` to a `postgresql+asyncpg://` URL to override the local default in [tests/conftest.py](tests/conftest.py).

Each pytest run creates a unique schema and builds its tables from SQLAlchemy metadata. Each test runs in a transaction that rolls back afterward. At teardown, pytest drops only that run's schema. The database persists across runs and tests require no migrations.
