# Browser application

Keep one `web/` directory at the repository root, alongside the services
in the [modular monolith proposal](../PROPOSAL.md). The authentication
pages work independently of the application bundle. Preserve the existing
redirect to `/account` after login. When the shell exists, link to `/app` from
there and use a normal link back to account management.

## Framework decision

Use **React, strict TypeScript and Vite** for the authenticated shell. The
reason to choose a client framework now is to give generated features a
single typed API client, predictable routing and testable UI components.
The cost is a second toolchain. Reevaluate this choice if the eventual
workflows need little more than server-rendered forms.

| Alternative | When to prefer it |
| --- | --- |
| Jinja with HTMX | Most state lives on the server and fragment updates cover the interactions. |
| Vue with TypeScript and Vite | The maintainers find single-file Vue components easier to review. The HTTP contract stays the same. |

## Route ownership

| Path | Behavior |
| --- | --- |
| `/sign-in`, `/sign-up`, `/account` and session actions | Existing FastAPI controllers and Jinja templates, with no JavaScript dependency. |
| `/app` and `/app/*` | Serve the HTML shell for page navigation. React Router uses `/app` as its base. |
| `/assets/*` and `/static/*` | Compiled app assets and existing authentication assets respectively. Missing files return 404. |
| `/api/<service>/*` | JSON only. Never return the HTML shell for a missing API route. |

## Integrate with the existing browser contract

1. Serve a data-free shell. Before loading protected data, request
   [`GET /account`](../authentication/server/controllers/authentication.py)
   with `Accept: application/json`. Keep the account summary and the
   `X-CSRF-Token` response header in memory. The browser sends the existing
   HttpOnly cookie. Use a normal document navigation to `/account` for
   sign-out and session management.
2. Validate the session on every protected request. Send exactly one
   `X-CSRF-Token` header on writes. The current
   [ProtectedToken dependency](../authentication/server/controllers/forms.py)
   parses URL-encoded fields and rejects a nonempty JSON body. Extract the
   session challenge comparison for reuse in a header-only JSON dependency.
   Preserve the existing form checks and enforce a streaming size limit
   before JSON parsing, including requests without a declared length.
   Keep the [synchronizer token](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html)
   bound to the authenticated session.
3. On 401, cancel pending reads, clear private state and navigate to
   `/sign-in`. On 403, distinguish permission denial from a stale challenge
   using a documented error code. Require a fresh page load for a stale
   challenge. Never replay a write under a newly signed-in account.
4. Scope the [content security policy](../authentication/server/controllers/security.py)
   change to the app HTML response. Its current
   [default policy](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Content-Security-Policy/default-src)
   blocks scripts and fetches. Add `script-src 'self'` and `connect-src 'self'`
   there, retain external same-origin CSS and keep the authentication policy
   intact. Keep HTTPS, origin checks and private response caching rules.

Build once with Node in a build stage and package the output with Python.
Use the [Vite manifest](https://vite.dev/guide/backend-integration) to link
hashed JS and CSS from the app shell. For the first local setup, run a Vite
watch build and refresh through the existing HTTPS FastAPI origin. This
trades hot reload for testing the real cookie and security policy behavior.

## Give generated features a predictable shape

```text
web/
  AGENTS.md                  # Reference feature, rules and check commands
  src/
    app/                     # Routes, navigation, providers, session startup
    api/                     # Generated schema types and one HTTP client
    ui/                      # CSS tokens, fields, tables, feedback
    features/
      <feature>/             # Route components, API operations and tests
  e2e/                       # Browser journeys through FastAPI
```

- **Contract first.** Define explicit FastAPI request and response models
  with examples and stable operation IDs. Export the JSON routers'
  [OpenAPI schema](https://fastapi.tiangolo.com/how-to/extending-openapi/)
  offline. Keep `openapi_url=None` in production. Generate TypeScript with
  `openapi-typescript` and wrap [openapi-fetch](https://openapi-ts.dev/openapi-fetch/)
  once for CSRF and error handling. Cover the existing content-negotiated
  account response with a small tested adapter. Its controller returns
  `Response` directly, so its JSON shape needs an explicit contract.
- **One owner per kind of state.** Put shareable filters, sort order and
  pagination in React Router search parameters. Keep sensitive
  searches out of URLs. Use TanStack Query for server records and invalidate
  affected lists and details after a successful save. Set
  [refetch and retry behavior](https://tanstack.com/query/latest/docs/framework/react/guides/important-defaults)
  explicitly. Avoid background polling that keeps idle sessions alive.
  Keep unsaved edits local to the form. Never overwrite them on refetch.
- **One visual vocabulary.** Start with CSS Modules, semantic HTML and a
  small set of shared controls. Carry over the [existing green palette,
  system font and focus treatment](../authentication/server/static/styles.css).
  Give application pages their own wide layout. Use persistent navigation,
  a page heading with one primary action, labelled filters and a table with
  aligned quantities. On narrow screens prioritize identifying columns and
  move secondary fields to detail pages. Keep the authentication stylesheet's
  centered body and global button rules out of the app.

## First task for an AI coding agent

> Build the authenticated shell using the existing account response. Show a
> link to account management and an empty navigation area when there are no
> registered features. Handle loading, expired session and temporary failure.
> Test direct navigation, keyboard focus and a narrow viewport. Use synthetic
> fixtures. Flag missing API fields. Do not invent roles or permissions.

Keep this first feature as the reference for future changes. For each task,
supply the service contract, allowed actions, example responses and expected
failure states. The UI may hide unavailable actions. The service independently
enforces access on every operation.

In CI regenerate types and check for drift, run strict type checking, lint,
Vitest with Testing Library, a production build and Playwright against
FastAPI. Test authentication with JavaScript disabled. With it enabled, test
a nested URL refresh, revocation in a second session, invalid CSRF headers,
and CSP on both HTML responses. Check that private data from a previous
session disappears on logout, account change and browser history restoration.
