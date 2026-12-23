# Account identification and sign-in

An account has a stable UUID. Its current username and each verified email identify the same account. All sign-in identifiers share the account's current password.

## Looking up an account

Call `Accounts.read(**kwargs)` with one key-value pair. You can pass a keyword directly or unpack a mapping.

```python
account = await accounts.read(username="alice")
lookup = {"email": "alice@example.com"}
account = await accounts.read(**lookup)
```

| Keyword | Value | Matches |
| --- | --- | --- |
| `id` | `UUID` | Stable account ID, including a disabled account |
| `username` | `str` | Current, case-sensitive username on an enabled account |
| `email` | `str` | Verified address on an enabled account |
| `session` | `Session` | Active session by its management ID, for example during logout |

A valid lookup returns the account or `None`. Missing, multiple, unknown or incorrectly typed arguments raise `TypeError`. To support another lookup, document the pair in the port and add a `case` in the adapter. The adapter never interprets caller-supplied keys as SQL column names.

## Changing identifiers and passwords

Run registration inside one transaction and roll it back on failure. `Registration.register` composes the same operations shown here.

```python
account = await accounts.create()
await account.usernames.set("alice")
await account.passwords.set(password)
email = await account.emails.create("alice@example.com")
```

Changing the username retires the previous username. Changing the password invalidates sessions issued against the previous password version. For a known account, `await account.passwords.verify(password)` checks its current password without looking up a username or email.

New emails are pending. The database's email verification functions confirm ownership separately. The email adapter stores the original address as UTF-8 bytes and uses a keyed digest of the normalized address for lookup. The address itself is readable in the database.

## Signing in

```python
authentication = Authentication(accounts)
session = await authentication.login("alice", password)
# After email verification, the same password works with the address.
session = await authentication.login("alice@example.com", password)
```

Usernames cannot contain `@`. The service routes inputs containing `@` to the email lookup. Both routes raise `Unauthorized` for unsuccessful authentication.

The service uses `passwords.verify_version` to retain the version it checked. Session issuance rechecks the identifier, enabled status and password version together. The issued session carries the raw token once. Subsequent session reads return only the management ID. The ID alone does not authenticate a request.
