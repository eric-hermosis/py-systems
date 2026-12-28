[Authentication](../README.md) / Browser authentication

# Browser authentication

## Start locally

Initialize a fresh database and set the four authentication keys as described
in the [development guide](development.md#1-initialize-postgresql).
Use a locally trusted certificate for `localhost` and keep the private key
outside the checkout. With the default `API_ORIGIN=https://localhost:8000`,
run the following command with your certificate paths.

```sh
uv run uvicorn server.entrypoint:api --host 127.0.0.1 --port 8000 \
    --ssl-certfile "$TLS_CERT" --ssl-keyfile "$TLS_KEY" \
    --no-proxy-headers --no-access-log --no-server-header
```

Open [sign-up](https://localhost:8000/sign-up). Register a username and a
unique password, then sign in. Use a second browser profile to create a
second session and end it from the first profile.

## Browser contract

| Request | Result |
| --- | --- |
| GET `/sign-up`, GET `/sign-in` | HTML form with a hidden `csrf_token`. A temporary cookie identifies the pre-session. |
| POST `/sign-up` | Submit `username`, `password` and `csrf_token`. Both a successful registration and a username conflict redirect to `/sign-in` with 303. Neither starts a session. |
| POST `/sign-in` | The same form fields. Success sets a fresh session cookie and redirects to `/account`. Credential rejection returns the form with a generic 401. |
| GET `/account` | HTML account page with sign-out and session controls. Request `Accept: application/json` for the account UUID and contact verification status. |
| GET `/account/sessions` | JSON array of active sessions with management IDs, timestamps and an indicator of the current session. |
| DELETE `/account/sessions/{session_id}` | Submit the current session's `X-CSRF-Token` header. Returns 204, or 404 for an unknown or foreign target. |
| POST `/account/sessions/{session_id}/revoke` | HTML form equivalent that redirects after success. |
| POST `/sign-out` | Revoke the acting session, expire the cookie and redirect to sign-in. |

Use URL-encoded forms. The only HTTP login identifier is the exact username.
An email-shaped username remains a username. The JSON reads supply the
synchronizer token in the `X-CSRF-Token` response header. Submit that header
or the hidden form field exactly once on writes. Never put credentials, CSRF
tokens or session secrets in URLs. A session UUID only identifies a management target.

## Security boundaries

- [FastAPI dependencies](../server/controllers/dependencies.py) construct
  an account repository and inject services per request. The service saves
  the account when appropriate. Closing the dependency rolls back unfinished
  work, including the tentative account on a duplicate registration.
- The [CSRF checks](../server/controllers/forms.py) use a server-side
  [synchronizer token](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html#synchronizer-token-pattern).
  The temporary session is consumed once before a credential attempt. Reload
  the form after expiry or a rejected token. Authenticated forms use a separate
  token bound to the fresh session. Session validity is checked during each
  operation. A CSRF token alone grants no access.
- [Request protections](../server/controllers/security.py) require the configured
  HTTPS origin and host. Writes require an exact Origin or, if absent, the same
  origin in Referer. Fetch Metadata must indicate same-origin when present.
  Responses prevent caching, framing and third-party scripts. Cookies are
  host-only, Secure, HttpOnly and SameSite Strict, following the
  [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).
- The password check uses Argon2 for both valid and missing identifiers.
  New passwords must have 15 to 72 characters and score at least 3 in the
  offline zxcvbn estimator. Login continues to accept older credentials.
  Configure `AUTHENTICATION_PASSWORD_BLOCKLIST` with a local file of denied
  SHA-256 digests of exact UTF-8 passwords, one hexadecimal digest per line.
  This optional, operator-maintained set is loaded into memory at startup.
  Refresh the file and restart workers to update it. Password storage remains
  Argon2. No password is sent to an external checker.

## Where rate limits belong

The [OWASP authentication guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html#login-throttling)
calls for protection against attempts from many addresses targeting one account.
The application services charge attempts per exact username, including unknown
names. Current usernames are unique. Separate sign-in and sign-up budgets
keep a rejected registration from blocking login. Every attempt counts,
including a success. A full window produces 429 with `Retry-After` and further
attempts do not extend it.

The HTTP dependency separately limits credential form loads and submissions
per client address. This bounds activity across many usernames. It uses the
ASGI peer address. Configure any proxy to strip inbound forwarding headers,
preserve the public Host and forward the correct scheme. Trust forwarding
headers only from explicitly configured proxy addresses. Set connection, body
and request limits at the ingress as well.

Both layers use [atomic PostgreSQL counters](../server/adapters/limits.py)
shared across workers. Attempts and [CSRF challenges](../server/adapters/challenges.py)
have independent short transactions. Rolling back account work cannot refund
an attempt or restore a consumed pre-session. Expired records are removed in
bounded batches during writes. Configure all workers consistently.

| Setting | Default | Scope |
| --- | --- | --- |
| `LIMITS_WINDOW_SECONDS` | 60 | Fixed window starting at the first attempt |
| `LIMITS_LOGIN` | 10 | Per username |
| `LIMITS_REGISTRATION` | 5 | Per username |
| `LIMITS_CLIENT` | 60 | Per address across sign-in and sign-up forms |
| `API_PASSWORD_WORKERS` | 4 | Concurrent password submissions per worker. Saturation returns 503. |
| `API_MAX_BODY_BYTES` | 16384 | Credential and session mutation bodies, including streamed bytes |
| `API_MAX_LOGIN_PASSWORD_CHARS` | 1024 | Maximum password input accepted by the HTTP form parser |
| `API_PRE_SESSION_SECONDS` | 600 | Pre-session lifetime |

These are starting values. Tune them against real traffic, shared networks
and the worker memory budget. All HTTP paths inject the limiter. Trusted
Python callers constructing services directly must explicitly pass `limits=`
for equivalent enforcement. Contact and code flows are internal. Before
exposing them, add independent limits per normalized destination, account
and purpose across code replacements.

For deployment, supply a current compromised-password file, protect the
database with a dedicated role, verify TLS and proxy boundaries, and keep
sensitive headers, query strings and bodies out of access logs and traces.
See [HTTP tests](../tests/test_controllers.py) and [policy tests](../tests/test_policies.py).
