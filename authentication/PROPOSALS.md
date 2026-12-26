# Authentication audit before controller implementation

**Recommendation — settle the P0 contracts before writing handlers.** The most consequential decision is who ends a transaction. Rolling back every rejected request would discard some failed code attempts. Committing every request could persist unrelated changes. Make the application service responsible for each outcome and keep controllers thin.

This review covers the current working tree, including the provider catalog and the phone and session adapters. P0 items affect controller design. P1 items gate public exposure of the relevant flow. P2 items can follow independently. Priorities describe sequencing. Assess vulnerability severity separately.

Keep the existing parameterized SQLAlchemy operations, Argon2 and dummy password verification, separate HMAC keys, single-use codes, database ownership constraints and digest-only bearer token storage. Preserve the distinction between a public account UUID, a session management UUID and a secret token.

| Concern | Question |
| --- | --- |
| [Architecture](#architecture) | Who owns the operation and which contracts can callers rely on? |
| [Domain policy](#domain-policy) | What must remain true across transports and storage systems? |
| [Implementation](#implementation) | How do the adapters, handlers and deployment enforce those decisions? |

See [cross-cutting concerns](#cross-cutting-concerns) for examples and [controller readiness](#controller-readiness) for the work order.

## Architecture

### P0 — Application workflows and authorization

[Authentication](server/services/authentication.py) owns sign-in and session operations. [Registration](server/services/registration.py) owns enrollment and contact verification. Both use the accounts port and explicitly save their outcomes.

- Let controllers validate transport input, invoke one use case and map its result. Explicitly select one configured identifier and one credential. Never forward arbitrary request keys to `login(**identifier)`. A username containing @ remains a username.
- Derive the acting account from a resumed session. [UUID lookup](server/adapters/accounts.py#L116) includes disabled accounts. It establishes neither permission nor active status. Resolve management targets within the acting account. Keep direct session creation and dummy verification internal.

Inside an application service, keep account operations scoped to their owner. This example assumes enrollment policy has already accepted the inputs.

```python
account = await accounts.create()
await account.update(username)
await account.passwords.update(password)
await account.save()
```

At the controller boundary, pass validated fields to the injected service.

```python
issued = await authentication.login(username=username, password=password)
```

The controller maps a miss to a generic rejection and handles a newly issued token through the approved transport. It never builds a session from request-supplied account data.

**Accept when** service tests exercise each flow without FastAPI, and supplying a foreign account or session UUID cannot authorize an operation.

### P0 — Transaction ownership

[Account.save](server/adapters/accounts.py#L74) commits the entire shared session. The [login view](init.sql#L103) locks matching rows through transaction end. [Authentication.login](server/services/authentication.py#L43) saves failed phone guesses but returns early on password failures. These are deliberate differences a request wrapper must preserve.

| Outcome | Application responsibility |
| --- | --- |
| Code issued | Save before trusted delivery. Release database locks before network I/O. |
| Verification or login code rejected | Save recorded attempts, revocations and consumed ownership conflicts even when verification returns false. |
| Successful code login | Commit consumption and session creation together before returning a token. |
| Password login, resume or logout succeeds | Keep the existing explicit save. Publish results only after success. |
| Lookup miss, wrong password, failed session creation, exception or cancellation | Roll back remaining uncommitted work and close promptly. |

Use one fresh AsyncSession per request, shared by its collaborators. Keep explicit saves inside the use case. Never stage unrelated writes before a service that commits. A resume already commits activity, so recheck authorization inside a subsequent sensitive write.

**Accept when** a second connection sees five failed guesses persist across requests, an injected issuance failure leaves no partial session or consumed login code, and a failed login releases locks before subsequent account changes.

### P0 — Port contracts and errors

Keep database keys private. Specify successful password updates as returning `None`, credential misses as `None` or `False` according to the operation, and duplicate or stale writes as documented domain errors. Controllers should be able to handle those outcomes without importing SQLAlchemy. See [adapter conformance](#p0--adapter-conformance).

**Accept when** a static contract check covers adapter wiring, and port-level tests assert return values, duplicate and stale outcomes, foreign handles and delete/recreate behavior without inspecting SQL errors.

### P0 — Registration ownership

[Identifier indexes](init.sql#L84) allow pending duplicates across accounts. [Verification](init.sql#L378) consumes a valid code even when another owner wins. A pending email or number alone cannot identify a registration.

The registration service owns the association between the initiating client, pending account, exact contact and purpose across requests. Expose an opaque handle to the controller. Apply the [registration rules](#p0--registration-and-verification) before granting contact-based access.

### P0 — Dependency lifetimes

Create one engine and session factory per application process, inject request-scoped repositories and dispose the engine at shutdown. Keep startup validation and adapter construction in the application entrypoint. Verify that separate requests never share an active transaction.

### P1 — Delivery, abuse prevention and trust boundaries

- Keep delivery behind a trusted sender interface. Only the sender should receive the destination and raw code from the service. The controller receives a public acknowledgement. Verify with a fake sender that delivery follows commit and that a failed commit sends nothing.
- Enforce [send and guess limits](#p1--abuse-prevention) through a shared dependency across workers and transports. Make the application responsible for applying limits before expensive work.
- Limit access to contact values to authorized workflows. Keep credentials, tokens and contact values out of telemetry. Verify the boundary with the [deployment checks](#p1--database-and-operational-controls).
- If federation is enabled, isolate provider-specific authentication behind an application interface. A provider catalog row alone cannot authenticate a user. Require a validated provider result before issuing a local session. See [HTTP controls](#p1--http-and-optional-federation).

## Domain policy

### P0 — Registration and verification

**Current behavior.** Multiple accounts may hold the same pending contact. Only one can verify ownership.

The handle expires with the code. Verification, replacement, revocation or contact deletion ends the binding. Verification grants contact-based access without issuing a session or merging accounts.

**Remaining work.** Clean up abandoned enrollments without deleting established phone-only accounts.

**Accept when** two pending registrations can coexist, only one can claim ownership, and replay, swapped handles and deleted contacts fail without creating a session.

### P0 — Credentials and input

[Username updates](server/adapters/accounts.py#L59) hash raw UTF-8 and [password updates](server/adapters/passwords.py#L28) hash whatever the caller supplies. Neither defines enrollment policy. [Code parsing](server/adapters/codes.py#L74) also accepts variable-length ASCII for numeric verification.

- Reject blank usernames and set input and body limits before expensive work. Preserve exact username matching initially. Review possible collisions before changing case or Unicode normalization. Only username digests are stored.
- For single-factor password enrollment and changes, require at least 15 characters, support at least 64, check a compromised/common password blocklist and reject oversized input without truncation. Keep existing passwords usable at login. Require fresh proof for credential changes and protect the last usable sign-in method. Follow [NIST SP 800-63B](https://pages.nist.gov/800-63-4/sp800-63b.html).
- Validate against the configured code format. Preserve leading zeros for eight-digit phone codes. Bound token parsing and count malformed submissions toward request limits even when they never reach SQL.

**Accept when** boundary tests cover empty, Unicode, oversized and previously accepted inputs, leading zeros and reauthentication before changes. Password changes must still revoke all sessions.

### P1 — Abuse prevention

[Code issuance](init.sql#L296) replaces the active row. Five guesses apply to that row. Resends reset its counter. Password login also performs expensive work on misses.

Enforce shared, atomic send and guess limits per normalized destination, account when known, and client across workers and replacements. Add resend cooldowns and delivery budgets. Test alternating phone formats, workers and resends. A new code must not restore the guess budget. See [NIST](https://pages.nist.gov/800-63-4/sp800-63b.html).

### P1 — Session lifecycle

[Sessions](server/adapters/sessions.py) expose a token once. The [active view](init.sql#L131) filters disabled accounts without revoking their sessions. Re-enabling can restore access before expiry. The current idle timeout is 30 minutes and the absolute lifetime is eight hours. Password changes revoke all sessions.

**Proposed change.** Permanently revoke existing sessions when disabling an account. Verify that re-enabling the account requires a fresh login and that both expiry limits and logout still work independently.

### P1 — Retention

Set retention windows separately for abandoned registrations, expired codes, ended sessions and old password hashes. Document the purpose and deletion criteria for each. Verify that cleanup preserves live records and required history.

## Implementation

### P0 — Adapter conformance

- [Passwords.update](server/ports/passwords.py#L6) and its [implementation](server/adapters/passwords.py#L28) now return None on success. [Contract tests](tests/test_contracts.py) check collection signatures.
- [Account deletion](server/adapters/accounts.py#L208) now uses the public UUID. [Email](server/adapters/emails.py) and [phone](server/adapters/phones.py) deletion validate adapter handles internally. Preserve account scoping and stale-handle checks when changing these adapters.
- [Conflict tests](tests/test_adapters.py#L434) currently depend on driver exceptions and message text. Translate known uniqueness constraints and stale writes into documented domain errors using stable database identifiers. Keep expected credential misses as None or False. Roll back unexpected failures and surface a generic service error. Avoid catching every TypeError as bad credentials.

### P0 — Registration and input handling

The [registration adapter](server/adapters/registrations.py) binds a handle and client to the exact verification code. Keep the [registration rules](#p0--registration-and-verification) covered across requests. Apply request size limits before hashing and validate code strings against the provider configuration before database verification.

### P0 — Startup configuration

[Settings](server/settings.py) loads dotenv on import, omits Cryptography from the root settings and interpolates credentials into a URI. [Table metadata](server/adapters/tables.py#L25) reads the schema at import time. Import order can select the wrong schema and reserved characters can change URL parsing.

Load validated settings before binding metadata. Construct a SQLAlchemy URL from separate fields. Validate the four independent keys at startup.

**Accept when** invalid configuration fails before serving traffic without revealing secrets, credentials containing URL delimiters work and schema selection is deterministic.

### P1 — Delivery and browser sessions

[Code requests](server/services/authentication.py#L24) return a raw code or None. Delivery timing, errors and responses could disclose account existence.

Give a trusted sender the bound destination and code after commit. Return the same public acknowledgement for known, unknown, disabled and unverified destinations. Keep delivery off the response path, bound retries and suppress expired or superseded jobs. Test sender failure, status, body, timing and redaction. Preserve dummy password work on misses. See [OWASP authentication guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html).

For browsers use a Secure, HttpOnly, host-only cookie with explicit SameSite and CSRF protection on state changes, including login and logout. Keep tokens out of URLs and response logs. Clear cookies on logout. Test cross-site requests and cookie removal. See [session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html) and [CSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html).

### P1 — Database and operational controls

| Evidence and risk | Recommendation and acceptance check |
| --- | --- |
| [Contacts](init.sql#L50) retain reversible UTF-8 bytes alongside lookup digests. HMAC does not encrypt contact values. | Restrict reads, backups and exports. Minimize retention and document whether the threat model requires field encryption. Rehearse rotation separately for lookup and code keys. Username rekeying needs user input or re-enrollment because only digests remain. Verify lookups and outstanding-code behavior after key rotation. |
| [Example grants](init.sql#L406) omit account DELETE while the adapter exposes it. [Dummy verification](server/adapters/passwords.py) requires account zero. | Keep general DELETE unavailable. If deletion is required, provide a narrowly authorized operation excluding account zero. Review definer ownership, fixed search paths and PUBLIC execution on a fresh schema. Test as the actual backend role, including denials for provider edits, direct history writes and dummy deletion. |
| [Versioned updates](init.sql#L176) and code consumption lock rows. The [fixtures](tests/conftest.py) use savepoints on one connection per test. | Exercise real commits on independent connections with bounded waits. Race login against password change, simultaneous code use, competing owners and concurrent username changes. Require at most one code success, no surviving old-password session after change and predictable conflict handling. |
| [Hasher](server/adapters/passwords.py) offloads Argon2 to threads while login can hold a connection and locks. Expired sessions and codes remain stored. | Bound concurrent hash work, queue time, pool waits and request sizes. Load-test real and dummy verification together against a memory budget. Schedule bounded cleanup with explicit retention windows and verify live records survive. Review old password hash retention separately. |
| [Authentication routes](server/endpoints/authentication.py) print a callback URL and contain a dormant token-printing example. Database and validation errors can include inputs. | Remove debug output. Record outcome, operation, request ID and latency without passwords, codes, tokens, raw contacts or SQL parameters. Monitor throttles, failed logins, delivery failures and lock waits. Assert synthetic secrets never appear in errors, logs or traces. |

### P1 — HTTP and optional federation

An in-process check of the [mounted app](server/entrypoint.py) returned 200 for both forms, 303 for sign-in with state, 404 for POST /sign-up/basic and 500 for GET /api/callback/basic. The sign-in POST ignores the submitted principal. The callback accesses request.session without session middleware. These are unfinished routes. The redirect to an arbitrary client URL is in an inactive example.

Keep unfinished routes and provider buttons unavailable in deployed configurations. Align form fields and actions with the chosen use cases. Remove the hard-coded session and obsolete example. If federation is enabled, allowlist providers, bind one-time state to the browser, use PKCE, validate issuer and callbacks, and resolve return destinations from approved server-side values. Test rejected providers, missing or replayed state and unapproved destinations. Follow [RFC 9700](https://www.rfc-editor.org/rfc/rfc9700.html).

### P2 — Maintenance

- **Code hygiene.** Remove unused imports, standardize optional types and formatting, and add formatting, lint and static checks to CI. Keep cleanup separate from behavioral changes. Require clean checks for touched modules.
- **Contact adapters.** Email and phone repeat account-scoped query and mapping patterns. Share small query helpers where behavior is identical. Preserve explicit constructors, separate normalization and the shared [purpose-aware code contract](server/ports/codes.py). Run the same ownership and ordering cases through both ports.
- **Schema parity.** Compare [SQLAlchemy metadata](server/adapters/tables.py) with a fresh PostgreSQL schema created from [init.sql](init.sql) in CI. Check columns, constraints and indexes. Test view behavior, functions and permissions against that schema.

## Cross-cutting concerns

| Flow | Architecture | Domain policy | Implementation |
| --- | --- | --- | --- |
| Passwords | Account-scoped Passwords port | Enrollment rules and fresh proof | Argon2 and bounded concurrency |
| Sessions | Service establishes acting identity | Idle and absolute expiry | Digest lookup and cookie handling |
| Verification | One codes collection per contact, explicit purpose per call | Single use and five wrong guesses per code | Atomic SQL update |
| Transactions | Service chooses when to save | Failed guesses persist | Shared AsyncSession and explicit commit |
| Registration | Service owns pending enrollment | Proof precedes contact access | Expiring server-side binding |
| Rate limiting | Shared enforcement across workers | Replacement preserves the overall guess budget | Atomic counters using normalized destinations |
| Delivery | Trusted sender receives secrets | Only eligible contacts receive login codes | Post-commit dispatch and bounded retries |

## Controller readiness

### Verification matrix

**Verification** — The initial audit covered 31 tests. Run the expanded suite with `uv run pytest -q` on disposable PostgreSQL 18. The separate HTTP checks above describe scaffolding. Restricted-role and concurrent transaction checks remain proposed.

| Existing coverage | Add next |
| --- | --- |
| [Adapters](tests/test_adapters.py) — ownership, expiry, conflicts, disabled accounts | Real commits, competing writes and restricted grants |
| [Authentication](tests/test_authentication.py) — password and phone login, replacement, replay, logout | Failed-request cleanup, rollback on issuance failure, cross-request throttling |
| [Registration](tests/test_registration.py) — enrollment, client binding, replay, expiry and ownership conflicts | Delivery failures and abandoned enrollment cleanup |
| [Providers](tests/test_providers.py) — custom lookup and provider switches | Configuration startup, format changes, schema parity and key rotation rehearsal |
| Manual HTTP smoke checks | Authorization, validation, response equivalence, CSRF, redirect safety and secret redaction |

### Readiness checklist

- [ ] **P0 · Architecture** — Agree on service ownership, authorization, transaction outcomes, port errors, registration binding and dependency lifetimes.
- [ ] **P0 · Policy** — Confirm enrollment, credential, verification and reauthentication rules.
- [ ] **P0 · Implementation** — Align adapters, validate startup and demonstrate commit and rollback outcomes across independent connections.
- [ ] Implement controllers against those contracts and add HTTP tests alongside each flow.
- [ ] **P1** — Before enabling traffic, pass the relevant security and operational checks and verify deployment privileges.
- [ ] **P2** — Track cleanup, static checks and schema parity separately.
