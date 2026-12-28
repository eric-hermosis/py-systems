[Authentication](../README.md) / Service guide

# Use the Python services

These examples assume an async caller with a request-scoped `accounts`
repository. See the [complete setup](development.md#run-a-service-example)
for imports, keys, engine creation and teardown. Each request gets a new
repository. Keep only the values needed for the next request.

```python
from server.services.authentication import Authentication
from server.services.registration import Registration

registration = Registration(accounts)
authentication = Authentication(accounts)
```

## Choose a flow

| Starting point | Registration | Later sign-in |
| --- | --- | --- |
| Username | `register(username=..., password=...)` | Username and password |
| Email | `request_code(email=..., password=..., client=...)`, then `verify` | Verified email and password |
| International phone | `request_code(phone=..., client=...)`, then `verify`. Password optional. | Fresh phone login code or an enrolled password |

### Register a username

```python
account = await registration.register(username="alice", password=password)
account_id = account.id
```

Registration accepts nonblank usernames up to 128 characters. It screens
new passwords of 15 to 72 characters for predictable choices. The browser
[configuration](browser.md) also supports an offline password blocklist. Passwords can be text or UTF-8 bytes. The service saves
the account without opening a session. A username alone does not count as a
verified contact.

### Register a contact

Choose exactly one contact per request. The trusted caller supplies a
nonempty `client` from its own pre-login session. Never let a form field
select the client binding.

```python
handle, delivery_code = await registration.request_code(
    email=address, password=password, client=client_session_id
)
```

For phone-only registration, use this call instead.

```python
number = "+1 (415) 555-2671"
handle, delivery_code = await registration.request_code(
    phone=number, client=client_session_id
)
```

**Only the handle goes back to the requesting client.** Give the code to a
trusted sender for private delivery to the supplied contact. Keep codes and
handles out of logs. The project does not include a sender.

On submission, pass the original handle and trusted client session along with
the entered string. Use a fresh service instance for this request.

```python
account = await Registration(accounts).verify(handle, submitted, client=client_session_id)
if account is not None:
    account_id = account.id
```

The result is `None` for rejected proof, a stale handle, a mismatched client
or a lost ownership claim. A successful result proves contact ownership.
The user still needs to sign in. [Registration tests](../tests/test_registration.py)
cover replacement, duplicate owners, disabled accounts and replay.

## Password sign-in

```python
issued = await authentication.login(email=address, password=password)
if issued is not None:
    token = issued.token
```

Pass one explicit lookup keyword. `username="alice@example.com"` and
`email="alice@example.com"` may select different accounts. Replace `email`
with `username`, `phone` or a [configured password provider](database.md#providers)
as appropriate. Reject arbitrary incoming field names at the transport boundary.

## Phone sign-in

A verified number can receive a fresh login code when the provider permits it.
A registration code cannot sign the user in.

```python
delivery_code = await authentication.request_code(phone=number)
```

A missing, disabled or unverified account cannot receive a login code.
On `None`, skip delivery. Keep the same public acknowledgement for all
destinations. For a subsequent submission, keep the code as a string so any
leading zeros survive.

```python
issued = await Authentication(accounts).login(phone=number, code=submitted)
```

The service accepts login codes only by phone. Changing the provider catalog
alone does not enable another sign-in flow.

## Sessions

A newly issued session carries the bearer token. Keep that secret separate
from the session UUID used for management. Resume the token on the next
request before acting on an account.

```python
resumed = await authentication.resume(token)
if resumed is not None:
    account, current = resumed
    active = await account.sessions.list()
    if logging_out:
        await authentication.logout(current)
```

- `resume` returns `None` for an unknown, malformed, revoked, idle or expired
  token or a disabled account. Success updates activity.
- Listing neither refreshes activity nor discloses tokens. To revoke another
  session, select it from the authenticated account's list, call
  `await account.sessions.delete(selected)`, then `await account.save()`.
- Sessions expire after 30 minutes idle or eight hours from issuance. Password
  updates revoke all sessions. Disabling an account blocks access while
  disabled. Re-enabling it can restore an otherwise valid session.
- Direct `account.sessions.create()` assumes authentication already succeeded.
  Use the service for sign-in.

## Contact codes

For an **existing, authorized account**, the lower-level contact operations
let trusted code enroll an additional email or phone. The caller owns the
save in this example.

```python
from server.ports.codes import Purpose

email = await account.emails.create(address)
delivery_code = await email.codes.issue(purpose=Purpose.VERIFICATION)
await account.save()
```

Deliver after saving. In a later request, re-establish the acting account
and resolve the same pending contact within it.

```python
email = await account.emails.read(address)
if email is not None:
    verified = await email.codes.verify(submitted, purpose=Purpose.VERIFICATION)
    await account.save()  # Persist recorded attempts even when verified is False.
```

Phones use the same `codes` API. Verification requires a pending contact.
`Purpose.LOGIN` requires a verified contact and preserves its verification
timestamp. The default email format is a URL-safe token and the default phone
format is eight digits. Pass the entire string. Codes expire after ten minutes,
five counted wrong guesses, replacement or consumption.

`await account.is_verified()` checks for any verified email or phone. Removing
the last one clears this status. A phone-only account can add a username later
with `await account.update(username)` followed by `await account.save()`.

## Failure handling

| Result | Caller action |
| --- | --- |
| `None` from sign-in or verification | Treat as rejection. Do not expose whether an account exists. |
| `TypeError` from unsupported combinations | Check the calling code and validate the transport shape. A login takes one identifier and one credential. |
| `ValueError` from enrollment | Check contact syntax, client binding, password requirements and provider availability. |
| `UsernameTaken` | Roll back the failed account creation. The HTTP layer uses the same redirect as a successful registration. |
| `RateLimited` | Wait for the indicated `retry_after` interval before resubmitting. |
| Storage exception | Roll back or close the request session. Uniqueness and stale-write errors can still surface as database exceptions. Keep database details private. |

Services explicitly commit their own outcomes. Always close the session on
exit. See [transaction boundaries](architecture.md#transaction-boundaries)
and the [authentication tests](../tests/test_authentication.py).
