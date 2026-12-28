# Local administration MVP plan

1. **Local runtime.** Use the shared uv workspace and the authentication package,
   templates and FastAPI factory. Start an isolated local PostgreSQL cluster
   and a loopback-only HTTPS server. Separate development and test databases,
   credentials and schemas. Keep all generated state in ignored directories.
2. **Access rules.** Implement a small, replaceable authorization service
   with a fixed role catalog. Let an organization own its memberships,
   invitations, ownership and audit history. Serialize changes on the
   organization row so invitation acceptance, access changes and audit writes
   commit in one root save. Keep platform provisioning in a local CLI.
3. **API.** Use the authenticated account UUID and session CSRF token.
   Never trust the browser for the actor or their permissions. Keep invites
   single-use, expiring and revocable. Deliver to a private local outbox.
4. **UI.** Serve one React and TypeScript build from FastAPI. Provide a
   directory, enrollment, role assignment, suspension, removal, ownership
   transfer, settings and activity. Include account and organization switching.
5. **Verify.** Exercise ports and services with PostgreSQL, test browser
   requests and the service graph, generate client types from OpenAPI, then
   run frontend checks and browser journeys with disposable test data.

## MVP decisions

The access boundary is the organization. Its children are bound to its
internal key and session. Using one aggregate here replaces the earlier
idea of separate invitation and membership commits. There is no distributed
transaction, event bus or worker. This trades write parallelism within a
single organization for straightforward consistency.

Permissions live in a read-only local role catalog. Roles can be assigned
but their definitions are code. Organizations depends on authorization's
public interface. Authentication and authorization are independent. Only
the application wires all three. The existing authentication package keeps
its standalone `server` import path via the launcher.

The [OAuth profile](../authorization/README.md) adds a separate authorization
schema, grants and scoped JWTs for delegated reads. The application mediates
the approving login and current membership without adding a service dependency.
The built-in browser still uses sessions and CSRF.

A later deployment could use one Python web process serving the compiled
assets and one PostgreSQL instance. Real email delivery, certificate trust,
production secrets, backups and a review of authentication and authorization
policy remain deployment work. Demo credentials and local mail are for
synthetic data only.
