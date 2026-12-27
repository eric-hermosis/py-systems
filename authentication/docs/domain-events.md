[Authentication](../README.md) / Proposed architecture

# Domain events and transactional publication

**Status — proposed.** The repository has no publisher, outbox, dispatcher or
event subscribers. The following design describes an extension to the
[current transaction boundary](architecture.md#transaction-boundaries).
Adopt it when a consumer needs a durable reaction to a committed change.

## First use case

Suppose a profile service needs to provision a profile after registration.
It should see one fact per completed enrollment. Creating a pending account
is too early. Many clients never submit a code, and two clients may try to
claim the same contact.

| Proposed event | Stage it when | Do not stage it when |
| --- | --- | --- |
| `AccountRegistered` | `Registration.register` has staged credentials, or `Registration.verify` has won the ownership claim | A contact code was requested, verification failed or a handle was replayed |
| `SessionCreated` | `Authentication.login` has obtained a new session | Credentials failed, session creation returned None, or a session was resumed |

Start with the service that knows the outcome. A repository insert alone
cannot distinguish a pending enrollment from a completed registration.
Direct adapter calls would bypass service events. If a future consumer needs
every database transition, revisit where that event originates.

## Proposed contract

Define immutable event values and a publisher port in `server/ports/events.py`.
Inject the publisher alongside `Accounts`. Give each event a unique ID, UTC
occurrence time, type, schema version and public account UUID. A session event
may include its management UUID. Use an explicit list of permitted fields.

Never serialize an account or session object wholesale. Exclude passwords,
hashes, bearer tokens, codes, registration handles, client bindings, keys and
raw contact values. Keep code delivery on a separate trusted sender interface.
A general subscriber should never need a verification secret.

This proposed call would run after the workflow succeeds.

```python
await publisher.publish(AccountRegistered(account.id))
await account.save()
```

Here `publish` stages a PostgreSQL outbox row on the **same AsyncSession**
as the account. Only `account.save()` commits. The publisher must neither
commit independently nor contact external systems inside that transaction.

```mermaid
sequenceDiagram
    participant S as Application service
    participant D as PostgreSQL
    participant W as Dispatcher
    participant H as Handler
    S->>D: Stage account or session changes
    S->>D: Stage event on the same connection
    S->>D: Commit both changes
    W->>D: Claim a committed delivery
    W->>H: Deliver event with stable ID
    H-->>W: Acknowledge
    W->>D: Mark delivery complete
```

Publishing directly before commit can expose rolled-back state. Sending
only after commit leaves a crash window between the write and delivery.
The [transactional outbox pattern](https://docs.aws.amazon.com/prescriptive-guidance/latest/cloud-design-patterns/transactional-outbox.html)
stores the intent to deliver alongside the change.

## Delivery and failure semantics

- Use PostgreSQL for the initial outbox. Each independent subscriber needs
  its own completion state. One handler's success cannot acknowledge another.
- Claim work in a short transaction, release database locks before network
  calls and reclaim abandoned work after a lease expires.
- Expect at-least-once delivery. A crash after handler success but before
  acknowledgement can cause redelivery. Deduplicate by subscriber and event
  ID alongside the handler's effect, or pass the ID to an idempotent downstream API.
- Bound retries, expose exhausted attempts for inspection and monitor the age
  of pending work. Define retention and replay policy before production use.

Keep credential checks, ownership constraints, failed-attempt accounting,
session creation and password-change revocation synchronous. These rules
already protect the transaction that produces an event.

## Acceptance checks before adoption

1. With two independent database connections, verify staged events are
   invisible before commit. Force a rollback and confirm neither write survives.
2. Verify the two registration paths emit one completion each. A lost ownership
   claim should persist code consumption and emit no completion.
3. Verify an unsuccessful login and a successful resume emit no session creation.
4. Simulate a worker crash after handler success. Redelivery must not duplicate
   the effect or prevent another subscriber from completing.
5. Inspect stored payloads and failure logs with synthetic secrets. Confirm
   only approved fields survive serialization.
