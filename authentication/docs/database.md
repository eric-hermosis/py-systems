[Authentication](../README.md) / PostgreSQL and providers

# PostgreSQL and providers

[init.sql](../init.sql) is the schema source of truth.
[SQLAlchemy metadata](../server/adapters/tables.py) gives the adapters typed
references to tables, views and schema functions. Creating tables from that
metadata alone would omit the views, functions and seed data.

During development, edit both files when changing the storage contract.
Validate against a fresh schema using the [test fixture](../tests/conftest.py).
Introduce migrations when an environment needs to preserve its data across
schema changes.

## Data model

```mermaid
erDiagram
    accounts_table ||--o{ identifiers_table : owns
    providers_table ||--o{ identifiers_table : classifies
    accounts_table ||--o{ passwords_table : versions
    accounts_table ||--o{ sessions_table : starts
    identifiers_table ||--o{ codes_table : receives
```

An account may exist before it has any credentials. Each identifier belongs
to one account and one provider. Each code belongs to one identifier.
The [registration service](../server/services/registration.py) combines a random
handle with the trusted client session. The code stores a unique digest of
that binding. Replacing the code invalidates the old handle.

| Data | Representation and consequence |
| --- | --- |
| Account | Public UUID for application references, internal integer key for joins. Account zero is disabled and reserved for dummy password checks. |
| Username | HMAC of exact UTF-8 input plus version and retirement time. The original text cannot be recovered from the digest. |
| Email | Original UTF-8 bytes plus a keyed lookup digest of the normalized address. Syntax validation skips deliverability checks. |
| Phone | Original UTF-8 bytes plus a keyed lookup digest of the E.164 number. Input requires a leading international `+`. |
| Password | Versioned Argon2 hashes. [The adapter](../server/adapters/passwords.py) offloads hashing and verification to a thread and uses the dummy hash for missing credentials. |
| Session | Management UUID, SHA-256 digest of a random token, activity, absolute expiry and revocation timestamps. |
| CSRF challenge | A random synchronizer token and expiry keyed by a digest of the browser context. |
| Attempt counter | Keyed digest of action and subject, attempt count and window expiry. [These budgets](browser.md#where-rate-limits-belong) are shared across workers. |
| Code | Unique code ID, HMAC, purpose, attempt count and lifecycle timestamps. Numeric code digests also bind provider, identifier and purpose. |

Email and phone values remain readable in the database. Their HMACs support
lookup. Restrict access to raw rows, backups, SQL parameters and exports.

## Read paths

| View | Use |
| --- | --- |
| `identifiers_view` | Read, insert and delete non-username identifiers. The adapters scope queries to the account and provider. |
| `login_identifiers_view` | Find current usernames and verified identifiers. The accounts adapter filters disabled accounts and providers. Row locks stabilize a match through session issuance. |
| `current_password_view` | Resolve the latest password version for each account, including the dummy account. |
| `open_verifications_view` | Find an enabled account by a verification binding. The account uses the same view to resolve its pending identifier before consuming the code. |
| `active_sessions_view` | Find the owner of a session and filter disabled accounts, revocation and absolute expiry. [The session adapter](../server/adapters/sessions.py) adds the idle cutoff for lookup, resumption and listing. |

A UUID lookup reads the account table directly. Do not substitute it for
a login lookup or token validation.

## Write rules

**Username changes.** The adapter reads the current version and passes it
to `append_username_function`. The function locks the account, checks the
expected version, retires the previous username and inserts the next version.
A uniqueness conflict rolls back the retirement in the same call. Retired
names can be reused.

**Password changes.** `append_password_function` checks the version, appends
the hash and revokes existing sessions in the same transaction. Keep revocation
inside that write even if notifications later become asynchronous.

**Contact ownership.** A pending address or number can appear on different
accounts. A per-account index prevents duplicates on one account. The
`identifier_owner_index` permits only one current owner per provider and
digest. If two accounts verify the same contact, the losing claim can consume
its code and still return failure. Commit that outcome.

**Code lifecycle.** `issue_code_function` checks account, provider, purpose and
verification state, revokes the prior open code and issues a replacement.
`verify_code_function` checks the original binding, expiry, attempts and
purpose. A successful login code leaves contact verification time unchanged.
The attempt limit applies to a single code. Cross-request throttling across
replacements is still [proposed](../PROPOSALS.md#p1--abuse-prevention).

## Providers

The catalog has three built-in providers. These are the initial settings.

| Provider | Password lookup | Code format | Login codes |
| --- | --- | --- | --- |
| Username | Current username | None | Disabled |
| Email | Verified address | Token | Disabled |
| Phone | Verified number | Numeric | Enabled |

`provider_enabled` controls login lookup and code operations. Disabling a
provider preserves identifiers and existing sessions. `provider_code_format`
accepts `token`, `numeric` or SQL NULL. `provider_login_codes` requires an
enabled code format. A configured provider still needs an application flow.

### Add an employee ID password lookup

1. Use a role authorized to change the provider catalog.

   ```sql
   INSERT INTO authentication_schema.providers_table (provider_name, provider_code_format)
   VALUES ('employee_id', 'numeric');
   ```

2. Enroll the employee identifier through `identifiers_view` and verify
   ownership through the directory integration. Use the same normalization
   and keyed digest function for enrollment and lookup.
3. Opt in when constructing the accounts repository.

   ```python
   from server.adapters.accounts import Accounts
   from server.services.authentication import Authentication

   accounts = Accounts(keys, session, password_lookups={"employee_id": employee_hmac})
   issued = await Authentication(accounts).login(employee_id="E123", password=password)
   ```

[The provider tests](../tests/test_providers.py) include a complete example.
Custom identifiers do not count toward `account.is_verified()`, which checks
email and phone only. A new federated protocol also requires issuer and
credential validation in application code.

## Roles and permissions

The grants at the end of [init.sql](../init.sql) are commented examples.
They assume a separate trusted backend role without schema ownership or
catalog write access. The functions run with a fixed search path and their
public execute privileges are revoked. Account deletion is exposed by the
adapter but absent from the example backend grants. The test role creates
schemas, so passing the suite does not establish least-privilege access.
See [the outstanding operational checks](../PROPOSALS.md#p1--database-and-operational-controls).
