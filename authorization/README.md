# OAuth authorization server

## Implementation plan

1. Keep authentication and authorization independent. The application resolves
   the browser session, checks consent CSRF, obtains trusted organization facts
   and passes IDs to authorization. No session cookie enters a grant or JWT.
2. Register public clients with exact HTTPS callbacks and an explicit subset
   of the available read scopes. Require consent for one organization per grant.
3. Persist a short-lived one-use code bound to the client, redirect and S256
   challenge. Use a PostgreSQL grant root to serialize exchange, refresh and
   revocation. Store only digests of opaque credentials.
4. Issue signed JWT access tokens, advertise metadata and public keys, rotate
   opt-in refresh tokens and revoke the entire grant on credential reuse.
5. Add bearer-only member and activity endpoints. Check the active grant,
   approving login, current membership and role on each request. Preserve the
   existing session and CSRF contract for the first-party browser.
6. Verify the ports, PostgreSQL invariants and complete HTTP flow with real
   sessions, including negative and concurrent cases.

## Service boundary

[Authorizations](server/services/authorizations.py) owns grants, scopes, code
exchange, token validation and revocation. [Access](server/services/access.py)
continues to own role policy. Neither service imports authentication or
organizations. A caller checking delegated access uses the public service.

```python
from uuid import UUID

from authorization.public import Authorizations, Delegation


async def read_directory_grant(
    authorizations: Authorizations, token: str, organization_id: UUID,
) -> Delegation:
    return await authorizations.verify(
        token, organization_id=organization_id, required=frozenset({"members.read"}),
    )
```

[Application composition](../application/oauth.py) maps invalid credentials
to 401 and a wrong organization or insufficient scope to 403. It separately
checks the approving login through authentication, then passes account and
membership IDs to [organization administration](../organizations/server/services/administration.py).
The latter checks current permissions under a shared organization lock.
The browser workspace still uses its session cookie and CSRF protection.
Bearer credentials cannot select a more privileged cookie-based operation.

A grant is tied to the approving login in this deployment. Only the application
interprets the opaque context ID. No cookie, session ID, refresh token or role
appears in the JWT. Bearer requests never extend the browser's idle deadline.
Sign-out, session revocation, account disablement or inactivity stop access
and refresh. Suspension blocks access while suspended. Rejoining with a new
membership cannot reactivate an old grant. Each check uses its own transaction.
An operation already authorized can finish during a concurrent revocation.

## Register a public client

Use the root [launcher](../dev). It creates a separate private RSA key at
`.local/authorization.pem` and initializes the missing authorization schema.
The default client list is empty. Register only callbacks under your control.
For example, with a local HTTPS client listening on port 8101, start the
application with the following settings.

```sh
export AUTHORIZATION_CLIENTS='[{"id":"reports","name":"Reports","redirect_uri":"https://127.0.0.1:8101/callback","scopes":["members.read","activity.read"],"refreshable":true}]'
./dev
```

Restart the server to change registrations. Each ID has one exact HTTPS
callback without a query or fragment. No secret is issued. Omit
`refreshable` to disable refresh. Only enable it for clients able to keep
credentials private and serialize refreshes. See the
[OAuth security best current practice](https://www.rfc-editor.org/rfc/rfc9700.html#section-4.14).

Outside the launcher, set `AUTHORIZATION_SIGNING_KEY` to a private RSA PEM
file of at least 2048 bits, independent of TLS and authentication keys. Set
`API_ORIGIN` to the trusted HTTPS issuer. Initialize [init.sql](init.sql)
in the service database. `AUTHORIZATION_SCHEMA` selects the schema at import
time. With no signing key and no registrations the composed app omits OAuth
routes. Configuring clients without a signing key fails startup.

## Client flow

The [browser test](../web/e2e/oauth.spec.ts) runs a separate HTTPS callback
and exercises the full exchange. This profile supports public clients that
use a browser for consent and a direct HTTPS client for token and API calls.
It does not enable cross-origin JavaScript access.

1. Fetch `GET /.well-known/oauth-authorization-server` and compare the issuer
   to the configured origin. [RFC 8414](https://www.rfc-editor.org/rfc/rfc8414.html)
   describes the metadata. The public signing key is at `GET /oauth/jwks`.
2. Generate fresh random state and a separate high-entropy PKCE verifier for
   each attempt. Keep both at the client. Compute the unpadded base64url SHA-256
   challenge as specified by [RFC 7636](https://www.rfc-editor.org/rfc/rfc7636.html#section-4).
3. Navigate to `GET /oauth/authorize` with URL-encoded `response_type=code`,
   `client_id`, `redirect_uri`, `state`, `scope`, `code_challenge_method=S256`,
   `code_challenge` and the Hermosys extension `organization_id` (a UUID).
   Obtain the organization UUID from the workspace URL. The requested
   space-separated scopes must all be permitted by the client and membership.
   The server never redirects to an unregistered callback.
4. A cross-site arrival shows a same-origin continuation link so the existing
   Strict session cookie remains protected. Sign in in the separate tab if
   needed. Review the application, organization and scopes. The decision form
   requires a one-use, request-bound CSRF token valid for up to five minutes.
5. Verify returned `state` and `iss` for success and error responses before
   acting on either. See [RFC 9207](https://www.rfc-editor.org/rfc/rfc9207.html).
   Denial returns `error=access_denied`. Exchange a successful code within
   60 seconds. Send a form-encoded `POST /oauth/token` with
   `grant_type=authorization_code`, `client_id`, identical `redirect_uri`,
   `code` and `code_verifier`. Follow the
   [authorization code flow](https://www.rfc-editor.org/rfc/rfc6749.html#section-4.1).
6. Use the returned `access_token` only in `Authorization: Bearer <token>`
   on the matching HTTPS endpoint. See [RFC 6750](https://www.rfc-editor.org/rfc/rfc6750.html).
   Never put credentials in URLs or logs. Keep the callback free of third-party
   resources and remove the authorization response from browser history.

| Scope | Bearer-only GET endpoint | Data |
| --- | --- | --- |
| `members.read` | `/api/organizations/{id}/members` | Active directory, including names, email addresses and roles |
| `activity.read` | `/api/organizations/{id}/activity` | Organization audit entries, including actors and subjects |

The [JWT adapter](server/adapters/tokens.py) signs with RS256 and verifies a
pinned public key, algorithm, key ID, `at+jwt` type, issuer, exact audience
(`API_ORIGIN` followed by `/api/organizations`), timestamps and required
claims from [RFC 9068](https://www.rfc-editor.org/rfc/rfc9068.html).
The access token lasts at most five minutes. Its organization, subject,
client and scopes must also match the live grant. The public key alone
cannot establish revocation, login status or live organization access.

## Rotation and revocation

- For an opted-in client, form POST `grant_type=refresh_token`,
  `client_id` and `refresh_token` to `/oauth/token`. Optional `scope` can
  narrow the new access token within the original grant. Replace the old
  refresh token immediately. The grant expires one hour after approval.
- Form POST `client_id` and either credential as `token` to `/oauth/revoke`.
  A valid credential revokes its entire grant. Unknown tokens also receive
  HTTP 200 as described in [RFC 7009](https://www.rfc-editor.org/rfc/rfc7009.html).
- Only the token and revocation POSTs accept direct requests without browser
  origin headers or cookies. Browser-origin checks remain in place. Authorization,
  token and revocation requests share the application client-address throttle.

The [grant root](server/adapters/grants.py) owns the code and refresh history.
A row lock serializes transitions. A unique partial index permits one unused
refresh token per grant. The service saves the root on approval, exchange,
rotation and revocation. Valid credential replay commits revocation even
though the exchange fails. Other failures roll back. After a lost response
start a new authorization flow instead of replaying a consumed credential.

## Verification and limits

Run `./dev test` and `./dev e2e` from the repository root. For this service
alone, set `TEST_DATABASE_URI` to an asyncpg SQLAlchemy URL for the dedicated
`test_database` and run `uv run pytest -q` here. Tests create and drop only a
random schema. The root uv workspace locks both services' dependencies.

This is a local, read-only OAuth profile. It has one signing key, static
registrations and a single resource audience. Before deployment, plan key
rotation with an overlap period, expired grant cleanup, operator monitoring,
trusted HTTPS and a security review. There is no OpenID Connect identity
token, confidential client authentication, dynamic registration or delegated
write access.
