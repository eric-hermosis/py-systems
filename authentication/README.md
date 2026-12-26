# Authentication

This Python service manages accounts, credentials and sessions in PostgreSQL.
Applications should associate their data with the stable account UUID. A username,
email address or phone number can change owners.

**Development status.** The async Python services and PostgreSQL adapters work
today. FastAPI serves prototype forms. The routes do not yet call the services.
Email and SMS delivery, federated login, domain events and public authentication
controllers are still pending.

## Documentation

| I want to… | Start here |
| --- | --- |
| Run the project and try a complete sign-in | [Development guide](docs/development.md) |
| Understand dependencies and transaction ownership | [Architecture](docs/architecture.md) |
| Register, authenticate or manage sessions | [Service guide](docs/services.md) |
| Change the schema or add a password provider | [PostgreSQL and providers](docs/database.md) |
| Evaluate a publisher and transactional outbox | [Domain events proposal](docs/domain-events.md) |
| Review work remaining before public access | [Security and architecture audit](PROPOSALS.md) |
| Contribute a port, adapter or test | [Repository conventions](AGENTS.md) |

## Local development

From this directory, use Python 3.14, uv and PostgreSQL. Run `uv sync --locked`
to install dependencies. Follow the [database setup and runnable example](docs/development.md#run-a-service-example)
to register an account, log in, resume a session and log out.

Run `uv run fastapi dev` to preview [sign-in](http://127.0.0.1:8000/sign-in),
[sign-up](http://127.0.0.1:8000/sign-up) and the [route list](http://127.0.0.1:8000/docs).
Use the Python services to exercise real authentication.

## Registration

[Registration](server/services/registration.py) supports a username and password,
email with a password, or a phone with an optional password. Contact registration
requires a [separate verification request](docs/services.md#register-a-contact).
Registration never signs the user in.

## Contact codes

[Verification and sign-in codes](docs/services.md#contact-codes) have distinct
purposes. Only trusted delivery code should receive the raw secret.

### Email verification

Use the [registration flow](docs/services.md#register-a-contact) for new accounts
or [verify a contact on an existing account](docs/services.md#contact-codes).

### Phone-only accounts

A verified phone can receive a [fresh sign-in code](docs/services.md#phone-sign-in)
without a username or password.

## Providers

The [provider catalog](docs/database.md#providers) governs availability and
code formats. A new password lookup also needs application wiring.

## Sessions

[Authentication](server/services/authentication.py) issues a bearer token once.
Use [session resumption](docs/services.md#sessions) to establish who is acting.

## PostgreSQL tests

Run `uv run pytest -q` against a dedicated database whose role can create schemas.
See [test configuration](docs/development.md#run-the-tests) for the connection
URL and fixture isolation. The suite initializes its own schema and keys.
