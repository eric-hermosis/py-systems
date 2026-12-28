# Reusable FastAPI service architecture

> For the implemented local MVP, see the [runbook](README.md) and [MVP decisions](docs/mvp.md). The design below records the original proposal.

**Proposed baseline** — Deploy one Python application with two independent
services, authentication and authorization. Compose them in FastAPI. Keep
the service dependency graph acyclic and put every domain write behind an
aggregate root. Await direct, in-process Python calls. Add no message broker, event dispatch or internal HTTP.

The first milestone is a working access decision that survives swapping
either provider. It requires no assumptions about who uses the system,
which roles exist, or how resources are organized.

- [Repository coding specification](AGENTS.md) for all backend implementations
- [Service design template](docs/service-template.md) for each new service
- [Browser and AI-generated frontend proposal](docs/frontend.md)
- [Existing authentication architecture](authentication/docs/architecture.md)

## 1. Service boundaries and dependency direction

A **service** is a bounded module with a public Python interface, use cases,
aggregates and private persistence. It can own several aggregates and expose
several application service classes. For example, registration and session
management both operate on the same account root.

An arrow means the caller depends on the target. The dashed edges illustrate
a future protected use case. Only the solid edges are needed initially.

```mermaid
flowchart TD
    Web[FastAPI composition and request handling] --> Auth[Authentication]
    Web --> Access[Authorization]
    Web -.-> Feature[Future protected service]
    Feature -.-> Access
    Auth --> Values[Shared identity values]
    Access --> Values
    Feature -.-> Values
```

**Authentication and authorization are siblings.** The request adapter
resumes a session through authentication, converts the result into a
principal, then passes that value to a use case. The use case requests an
authorization decision. Authorization never calls back into authentication
or loads a protected object from the caller. The caller supplies trusted
resource facts. This removes two common sources of cycles.

### Proposed repository layout

```text
pyproject.toml                 # One workspace and application entrypoint
application/
  entrypoint.py                # create_app, lifespan, middleware, routers
  dependencies.py              # Request identity and dependency wiring
  graph.py                     # Allowed runtime service dependencies
contracts/
  identity.py                  # Principal value, no I/O
authentication/
  public.py                    # Narrow identity interface and outcomes
  server/                      # Existing implementation, namespaced imports
  tests/
authorization/
  public.py                    # Resource, decision and evaluation interface
  server/
    ports/                     # Aggregate protocols and collection ABCs
    services/                  # Evaluation and grant management use cases
    adapters/                  # PostgreSQL implementation and table metadata
    controllers/               # Only for exposed transports
  init.sql
  tests/
tests/architecture/            # Dependency and composition checks
web/                      # Independently built, served by FastAPI
```

Move composition out of the current [authentication factory](authentication/server/entrypoint.py)
incrementally. First qualify its `server.*` imports as
`authentication.server.*` and update test imports and launch commands together.
Keep the existing authentication tests green. Then let the root factory
include each [FastAPI router](https://fastapi.tiangolo.com/tutorial/bigger-applications/)
and own shared infrastructure lifetimes. A shared database engine is fine.
Each service owns its schema, session scope and write decisions.

Keep service-specific contracts in the provider's `public.py`. Export
immutable results, typed failures and interfaces. Keep package initializers
free of wiring. Only the composition root constructs concrete adapters.
No service imports `application`, another service's internals or its table
metadata. No cross-service SQL joins, triggers or cascading deletes. Refer
to other roots by public IDs. Shared values contain no service logic.

### Verify the DAG

Declare direct dependencies once in the composition layer. This example is
also a minimal executable check using Python's
[TopologicalSorter](https://docs.python.org/3/library/graphlib.html).

```python
from graphlib import TopologicalSorter

dependencies = {
    "authentication": set(),
    "authorization": set(),
}


def build_order(graph: dict[str, set[str]]) -> tuple[str, ...]:
    unknown = {target for targets in graph.values() for target in targets} - graph.keys()
    if unknown:
        raise ValueError(f"Unknown services: {sorted(unknown)}")
    return tuple(TopologicalSorter(graph).static_order())
```

The graph maps each consumer to its prerequisites. Add a protected service
with `{"authorization"}` as its dependency set. The composition layer and
shared values sit outside the service graph.

In CI compare discovered service packages with the graph keys. Resolve
absolute and relative imports, reject private or undeclared edges and check
injected service bindings against the graph. A dependency hidden behind a
port still counts. Test a missing node, a self-edge and an indirect cycle.
Run the graph check before constructing the application. A graph declaration
alone cannot detect an undeclared callback.

If A and B need each other, move the decision to the owner of the invariant,
pass an immutable value, or place coordination above both. A coordinator
cannot make two independently committed writes atomic.

## 2. Aggregate and transaction rules

Every backend service must use [ports and adapters](https://alistair.cockburn.us/hexagonal-architecture/)
and [DDD aggregates](https://martinfowler.com/bliki/DDD_Aggregate.html).
Follow the [coding specification](AGENTS.md) for Python types, naming,
PostgreSQL design and tests. Implement aggregate objects as ordinary Python
classes with explicit typed constructors. Dataclasses are excluded.

| Layer | Responsibility |
| --- | --- |
| Controller | Validate transport input, resolve the actor, invoke a use case and map its outcome. |
| Application service | Enforce authorization, obtain the root, invoke behavior and decide whether to save. |
| Aggregate root | Own the invariant and all changes to its children. Expose operations that name the intended change. |
| Port | Describe the singular root with a Python protocol and its collection with an ABC, following [Accounts](authentication/server/ports/accounts.py). |
| Adapter | Implement the port and enforce concurrency rules using database constraints, conditional updates or locks. |

**One command changes one aggregate in one owning service transaction.**
The collection passes the workflow's `AsyncSession` to every root it creates
or loads. The root stores it and shares it with its children. The service
chooses when to call `await root.save()`. Only that method commits aggregate
writes, following [Account.save](authentication/server/adapters/accounts.py).
Creation and deletion also go through the collection.

A service can answer queries with read-only projections. Every
query must enforce the same visibility rules as individual reads, including
counts, filtering and pagination.

Preserve the current [commit behavior](authentication/docs/architecture.md#transaction-boundaries).
Session resume commits activity and a rejected proof can consume an attempt.
Never share that transaction with an unrelated command. Close unfinished
work on exceptions or cancellation. Do not install a global commit-on-2xx
middleware. Technical state such as request throttles keeps its own lifetime.

If two changes must always succeed together, revisit aggregate ownership
before adding a cross-service workflow. A decision based on another service's
read is a snapshot. Document the race if the fact can change before commit.
For a strict invariant, put its enforcement at the write boundary.

## 3. Two replaceable security services

### Authentication owns proof of identity

Keep the existing [Account aggregate](authentication/server/ports/accounts.py)
and [server-rendered forms](authentication/docs/browser.md). Introduce a
narrow identity adapter around `Authentication.resume`. Only the web boundary
handles the browser credential. A successful resolution yields an immutable
`Principal(id: UUID)`. A missing, expired or revoked session yields no actor.
Provider failure is a separate unavailable outcome. The initial port in
`authentication/public.py` can be as small as this.

```python
from typing import Protocol

from contracts.identity import Principal


class Identity(Protocol):
    async def resolve(self, session_token: str) -> Principal | None:
        """Return the current principal or raise IdentityUnavailable on provider failure."""
        ...
```

Keep the existing account and session objects inside authentication.
Treat application code as trusted within the process. An actor UUID in a
request body never authenticates its sender.

Use the existing public account UUID as the initial stable principal ID.
Never reassign an ID. Keep it independent of any later provider's identifiers.
For an OpenID Connect replacement, map the validated issuer and subject pair
to that ID according to [OIDC Core §5.7](https://openid.net/specs/openid-connect-core-1_0.html#ClaimStability).
Never relink accounts automatically by email. Retain the application-facing
identity contract even if login screens or session storage change.

Use [NIST SP 800-63B-4](https://pages.nist.gov/800-63-4/sp800-63b.html)
to review authenticator, password, throttling and session policy before
deployment. For example, the current compromised-password file is optional.
Verify the blocklist is configured and effective during deployment review.
No assurance level or compliance claim is implied by this proposal.

### Authorization owns access decisions

Adopt the decision vocabulary of [OpenID AuthZEN Authorization API 1.0](https://openid.net/specs/authorization-api-1_0-final.html).
The protected use case enforces the decision. Authorization evaluates it.
Use the following in-process contract initially. An AuthZEN HTTP adapter
can be added if the policy provider moves outside the process.

```python
from typing import Protocol
from uuid import UUID

from contracts.identity import Principal


class Resource(Protocol):
    kind: str
    id: UUID


class Authorization(Protocol):
    async def allows(
        self, subject: Principal, action: str, resource: Resource
    ) -> bool:
        """Return a decision or raise PolicyUnavailable on evaluation failure."""
        ...
```

The subject comes from trusted identity resolution. The service chooses
a namespaced action and resolves the resource from authoritative state.
For creation, check the owning collection or parent. Introduce typed context
only when a rule needs it. [NIST SP 800-162](https://csrc.nist.gov/pubs/sp/800/162/upd2/final)
describes how subject, object, operation and environmental attributes can
inform later policies. Neither standard dictates our storage model.

**First implementation proposal** — An `AccessGrant` aggregate represents
permission for one subject to perform one action on one resource.

| Decision | Initial behavior |
| --- | --- |
| Identity | Unique key over subject ID, action, resource kind and resource ID. |
| Transitions | Grant activates access. Revoke deactivates it. A repeated operation on the same state is a no-op. |
| Concurrent edits | Enforce uniqueness and compare the expected revision in PostgreSQL. Reject stale changes. Keep revoked revisions to prevent stale reactivation. |
| Evaluation | Only a matching active grant permits access. Unknown action, missing grant or wrong resource denies. No wildcard grants or implicit role inheritance. |
| Administration | Start with a restricted operator command using the grant service. Record operator, target, action, change, time and revision atomically. No public grant-management endpoint or automatic privilege for the first signup. |

Keep evaluation separate from administrative writes. A protected operation
must receive an explicit allow before it proceeds. An unavailable evaluator
stops the operation and returns a temporary failure. Do not cache allows
across requests. Revocation affects the next evaluation. An already authorized
operation may finish, so require a stronger consistency design where that
window is unacceptable.

Follow [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)
for default denial and object-level checks. For a future list feature,
design a bulk decision or permitted-resource query before paginating.
Keep policy-specific queries behind the authorization interface.

Provider replacement has two parts. Run the same caller-facing tests
against the new adapter, then migrate identity links or grant data and
compare decisions on representative fixtures before switching. The decision
interface alone cannot transfer stored policy or guarantee equivalent rules.

## 4. HTTP and frontend boundary

Preserve [the current browser contract](authentication/docs/browser.md).
Authentication forms remain fully server-rendered. The [frontend proposal](docs/frontend.md)
covers the React shell, JSON CSRF validation and the separate content security
policy required for application scripts.

For new JSON endpoints use explicit request and response schemas with stable
operation IDs in [OpenAPI](https://spec.openapis.org/oas/v3.1.1.html).
Export the schema offline for client generation. Keep the production schema
route disabled. Use [RFC 9457](https://www.rfc-editor.org/rfc/rfc9457.html)
problem details with stable problem types and a request ID. Keep sensitive
values and exception text out of responses and logs.

Follow [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110.html) for HTTP
semantics. Distinguish missing authentication, denied access and unavailable
policy evaluation. Where editing uses a strong ETag and `If-Match`, check
the precondition atomically and return 412 on a stale version. Reserve 409
for a domain conflict. Keep browser redirects and form errors in their
existing HTML flows.

## 5. Implementation sequence and acceptance

| Increment | Evidence required |
| --- | --- |
| 1. Composition and graph | One factory starts the application. Existing authentication tests pass. CI rejects private imports, unknown providers and cycles. |
| 2. Identity boundary | A revoked session produces no principal. Replacing the local resolver with a test provider preserves a principal's ID and requires no caller changes. |
| 3. Authorization aggregate | Service and PostgreSQL tests cover default denial, grant, duplicate operation, wrong target, concurrent edit, revoke and audit persistence. |
| 4. End-to-end contract | Use a test-only protected operation with a synthetic resource. Sign in, verify denial, grant, invoke, revoke and verify denial again. Simulate evaluator failure and prove no write occurred. Repeat against a second implementation of the decision port. |
| 5. Browser shell | Authentication works without JavaScript. The application shell loads under the same HTTPS origin with no domain features or assumed roles. |

Stop there until concrete use cases establish the required policies. Defer
role models, tenancy, generic CRUD base classes and event infrastructure.
If a future committed change needs a durable independent reaction, revisit
the [existing event proposal](authentication/docs/domain-events.md). The
service that owns the commit is the place to evaluate publication guarantees.
