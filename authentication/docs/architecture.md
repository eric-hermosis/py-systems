[Authentication](../README.md) / Architecture

# Architecture

The application has two entry points for trusted Python callers.
[Registration](../server/services/registration.py) creates accounts and proves
contact ownership. [Authentication](../server/services/authentication.py)
checks credentials and manages sessions. Both take an
[Accounts](../server/ports/accounts.py) port. The caller constructs its
PostgreSQL implementation and controls the lifetime of the database session.

## Dependency map

FastAPI injects the services through [request dependencies](../server/controllers/dependencies.py).
The [browser guide](browser.md) explains the HTTP and application rate limits.

```mermaid
flowchart TD
    Caller[Python caller] --> R[Registration]
    Caller --> A[Authentication]
    Web[FastAPI controllers] --> Services
    subgraph Services[Application services]
        R
        A
    end
    R --> P[Account and related ports]
    A --> P
    Web -->|uses| Security[CSRF and client address limits]
    Services -->|use| Limits[Username limits]
    Caller -->|constructs| Adapter[PostgreSQL adapters]
    Adapter -->|implements| P
    Adapter -->|SQLAlchemy Core and asyncpg| DB[(PostgreSQL)]
```

| Layer | Responsibility | Where to look |
| --- | --- | --- |
| Transport | Render forms, validate browser requests and translate service outcomes into HTTP responses. | [Entrypoint](../server/entrypoint.py), [authentication routes](../server/controllers/authentication.py) |
| Services | Choose a workflow, call ports and decide which outcomes to commit. | [Registration](../server/services/registration.py), [Authentication](../server/services/authentication.py) |
| Ports | Define public types, operations and missing results. Singular objects use protocols and collections use abstract base classes. | [Account and Accounts](../server/ports/accounts.py), [Codes and Purpose](../server/ports/codes.py) |
| Adapters | Bind collaborators, normalize identifiers, compute digests and execute SQL. | [Accounts adapter](../server/adapters/accounts.py), [table metadata](../server/adapters/tables.py) |
| Database | Enforce ownership, version checks, code transitions and session revocation across concurrent writers. | [Schema and functions](../init.sql), [database guide](database.md) |

The [runnable example](development.md#run-a-service-example) and
[test fixtures](../tests/conftest.py) show dependency construction.
Services import domain contracts. They do not import FastAPI or SQLAlchemy.

## Who owns each operation?

An account is the root for changes to a single identity. Its collaborators
already know their owner and share the same database session.

```python
account = await accounts.create()
await account.passwords.update(password)
await account.update(username)
await account.save()
```

This is the persistence sequence inside username registration. Application
callers use `Registration.register` to apply enrollment checks first. The
password work runs before the username claim, including for conflicts.

| Owner | Operations and scope |
| --- | --- |
| [Accounts](../server/ports/accounts.py) | Create, find or delete accounts. A lookup returns the account that owns the requested identifier, session or verification. UUID lookup may return disabled accounts. |
| [Account](../server/ports/accounts.py) | Change username, verify a bound contact, check verification status and commit the shared transaction. |
| [Passwords](../server/ports/passwords.py) | Update and verify credentials, including the dummy check on a password lookup miss. |
| [Emails](../server/ports/emails.py) and [Phones](../server/ports/phones.py) | Manage contacts within an account. The individual contact owns its verification timestamp. |
| [Codes](../server/ports/codes.py) | Issue and consume one contact's codes. Each call specifies verification or login. A bound verification requires the same binding at both steps. |
| [Sessions](../server/ports/sessions.py) | Issue, resume, list and revoke sessions for one account. The authentication service decides when credentials justify issuance. |

Account lookup leaves session activity and verification attempts unchanged.
The service retrieves the owner first, then asks that account to act.
For example, `Authentication.resume` uses this sequence.

```python
async def resume(accounts, token):
    account = await accounts.read(session=token)
    if account is None:
        return None
    session = await account.sessions.resume(token)
    if session is None:
        return None
    await account.save()
    return account, session
```

The second check matters because the session can expire or be revoked
after lookup. Contact verification similarly checks the binding again when
consuming the code.

For password login, `accounts.for_password(username=name)` returns a candidate
even on a miss. In that case the candidate is a disabled account whose
`passwords.verify(password)` performs the dummy check and always returns
`False`. Only login identifiers are valid for this lookup.

Keep public account and session UUIDs separate from private database keys.
A UUID identifies a record. A resumed bearer token establishes the acting
account. Resolve session management targets within that account's collection.

## Trace a phone registration

A phone number alone cannot select a pending account. Two clients may start
registration for the same number. The binding below lets each client submit
only its own proof and lets PostgreSQL settle competing ownership claims.

```mermaid
sequenceDiagram
    participant C as Trusted caller
    participant R as Registration
    participant P as Account and code adapters
    participant D as PostgreSQL
    C->>R: request_code(phone, client)
    R->>P: Create account and pending phone
    P->>D: Insert account and identifier
    R->>R: Generate handle and combine it with the trusted client
    R->>P: Issue verification code with binding
    P->>D: Store both digests on the code
    R->>P: account.save()
    P->>D: Commit
    R-->>C: Handle and private delivery code
    Note over C: Deliver code privately, return only the handle
    C->>R: verify(handle, submitted, client)
    R->>P: accounts.read(verification=binding)
    alt Missing, expired or wrong client
        R-->>C: None
    else Matching pending verification
        P-->>R: Account
        R->>P: account.verify(submitted, binding=binding)
        P->>D: Record attempt and claim ownership if valid
        R->>P: account.save()
        P->>D: Commit even on rejected proof
        R-->>C: Account on success, otherwise None
    end
```

No session exists at the end of this sequence. [Phone sign-in](services.md#phone-sign-in)
requires a fresh login code. The same separation applies to email verification
and subsequent password login.

## Transaction boundaries

**A rejected request can still contain a write that must survive.**
[Account.save](../server/adapters/accounts.py) commits everything staged on
the shared `AsyncSession`. Use one request-scoped session per independent
workflow. Never mix unrelated writes into a service call that may commit.

| Outcome | What persists |
| --- | --- |
| Successful registration or code request | Account changes, issued code and any registration binding commit before the service returns. Delivery runs outside the transaction. |
| Rejected verification with a resolved binding or rejected phone login code | The service saves any recorded attempt, revocation or consumed ownership conflict. Malformed submissions can fail before SQL records a guess. |
| Successful login | Session creation commits with any login code consumption. Expose the token only after success. |
| Unknown identifier, wrong password or unresolved binding | The service can return `None` without calling save. Close the request session promptly to release any locks. |
| Resume and logout | Successful resume saves activity immediately. Logout saves revocation separately. Repeating logout has no additional effect. |
| Exception, cancellation or unsuccessful session creation | The request owner must roll back or close any unfinished transaction. A later rollback cannot undo a previous save. |

Login lookups hold locks until transaction end. A slow sender should never
hold those locks. Browser logout and session revocation use
`Authentication.revoke` to check the bearer, resolve the target within the
account and commit revocation while holding the acting session's row lock.

## Where to make a change

- For a new workflow, start with a service-level test and compose existing ports.
- For a new persistence operation, describe the port first, implement it in
  the matching adapter and run [contract tests](../tests/test_contracts.py).
- For a rule that must hold across writers, review [PostgreSQL constraints
  and functions](database.md#write-rules) and add a database test.
- For an independent reaction to a committed fact, read the
  [domain events proposal](domain-events.md). No publisher runs today.

See [controller readiness](../PROPOSALS.md#controller-readiness) for the
remaining transport, abuse prevention and operational work.
