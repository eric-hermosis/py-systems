# Shared storage for usernames, emails and phone numbers

**Draft · Deferred until phone support or a shared login lookup is needed**

Keep the operations on the objects that callers already know. With phone
support, registering an account could look like this.

```python
account = await accounts.create()
await account.update(username)
email = await account.emails.create(address)
phone = await account.phones.create(number)
await account.save()
```

For now, add `email.codes` against the existing email tables and functions in
[init.sql](init.sql). This proposal requires no changes to that work.
The current verification function accepts a code ID and digest alone. When
implementing `email.codes.verify`, also check that the code belongs to the
bound email and account before consuming an attempt.

## Decision to revisit

Store all three kinds in one `identifiers_table`. Use one login view and
one foreign key from a code to its identifier. Keep the [account](server/ports/accounts.py)
and [email](server/ports/emails.py) interfaces specific to their owners.
An eventual `Phone` can expose the same `Codes` operations as `Email`.
Callers have no need for a generic `Identifier` object or a kind argument.

The benefit is a single lookup and ownership rule for login. The cost is
conditional constraints and stricter control over writes to a shared table.
If only emails and phones need common verification, a smaller alternative is
to share storage for those two and leave username history in its current table.

## Ownership and lifecycle

| Rule | Username | Email or phone |
| --- | --- | --- |
| When can it identify an account? | Immediately upon assignment | After successful verification |
| How many can an account hold? | One current username | Multiple distinct values of each kind |
| What is stored? | Lookup HMAC only | Original value and lookup HMAC |
| What happens on replacement? | Retire the old version and append the next | Add or delete individual contacts |
| Can it receive a code? | Never | Only while pending |

For example, two accounts can add the same pending address. If the second
account verifies first, it owns that address. The first account's pending
row cannot block the claim or be used for login. Disabling the owner blocks
login while preserving ownership.

## Proposed PostgreSQL constraints

This sketch assumes the existing `accounts_table`. Only username rows carry
a version or retirement timestamp. Deleting a contact removes its codes.

```sql
CREATE TABLE identifiers_table (
    identifier_pk bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    account_pk integer NOT NULL CHECK (account_pk <> 0)
        REFERENCES accounts_table(account_pk) ON DELETE CASCADE,
    identifier_kind text NOT NULL
        CHECK (identifier_kind IN ('username', 'email', 'phone')),
    identifier_hmac bytea NOT NULL CHECK (octet_length(identifier_hmac) = 32),
    identifier_value bytea,
    identifier_created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    identifier_verified_at timestamptz,
    identifier_version bigint,
    identifier_retired_at timestamptz,
    CHECK (
        (identifier_kind = 'username'
            AND identifier_value IS NULL
            AND identifier_verified_at IS NULL
            AND identifier_version IS NOT NULL
            AND identifier_version > 0)
        OR
        (identifier_kind IN ('email', 'phone')
            AND identifier_value IS NOT NULL
            AND octet_length(identifier_value) > 0
            AND identifier_version IS NULL
            AND identifier_retired_at IS NULL)
    )
);

CREATE UNIQUE INDEX username_version_index
    ON identifiers_table(account_pk, identifier_version)
    WHERE identifier_kind = 'username';

CREATE UNIQUE INDEX identifiers_current_username_per_account_index
    ON identifiers_table(account_pk)
    WHERE identifier_kind = 'username' AND identifier_retired_at IS NULL;

CREATE UNIQUE INDEX distinct_contact_per_account_index
    ON identifiers_table(account_pk, identifier_kind, identifier_hmac)
    WHERE identifier_kind IN ('email', 'phone');

CREATE UNIQUE INDEX identifier_owner_index
    ON identifiers_table(identifier_kind, identifier_hmac)
    WHERE identifier_retired_at IS NULL
      AND (identifier_kind = 'username' OR identifier_verified_at IS NOT NULL);

CREATE VIEW login_identifiers_view AS
    SELECT account_pk, identifier_pk, identifier_kind, identifier_hmac
    FROM identifiers_table
    WHERE identifier_retired_at IS NULL
      AND (identifier_kind = 'username' OR identifier_verified_at IS NOT NULL);
```

Keep normalization and separate lookup keys in each adapter. Look up a
login by kind and digest, join the account to exclude disabled accounts,
and recheck eligibility when issuing a session. A UUID lookup remains
independent of this view.

## Writes and verification

- Keep `append_username_function` and its account lock. Check the expected
  version against username rows only. Retire and append in one transaction
  so a name collision leaves the previous username active.
- Bind each `Codes` adapter to the account, identifier and shared session.
  Reference `identifiers_table(identifier_pk)` from `codes_table` with
  cascading deletion. Derive the owning account from the identifier.
  Allow one open code per identifier using the existing partial index
  predicate on unused, unrevoked codes.
- In both code functions, lock the target row and require the bound account,
  a matching contact kind, pending verification and an enabled account.
  Match the submitted code ID to that row. Preserve the ten-minute lifetime,
  five-attempt limit, replacement revocation and single use. If another
  account wins the unique ownership claim, consume the valid code and
  return false as the current email function does.
- Restrict writes to operations that enforce these rules. In particular,
  direct inserts into the shared table could bypass username version checks.
  Limit contact creation and deletion to contact kinds and keep code writes
  inside the database functions.

## Migration and acceptance checks

1. Create the new table and indexes alongside the old tables. Rehearse
   the migration on a copy of the existing schema before cutover.
2. Pause writes for the cutover. Copy all username versions and email rows,
   preserving digests, original email bytes and timestamps. Map old email
   keys to new identifier keys explicitly. Username and email keys may overlap.
3. Repoint codes using that mapping. Preserve code IDs, digests, attempts,
   expiry and consumption state. Check row counts, code ownership and login
   results against the original tables and views before switching readers.
4. Update [SQLAlchemy metadata](server/adapters/tables.py), functions,
   grants and adapters together. Keep the old tables until validation passes.
   Roll back the cutover on any mismatch before resuming writes.
5. Exercise the ports against PostgreSQL. Cover stale username updates,
   collisions and reuse of retired names, pending duplicates across accounts,
   concurrent verification with one winner, wrong-owner codes, rejection of
   username codes, disabled accounts and cascading contact deletion. Confirm
   that a code issued before migration still works for its original email.
