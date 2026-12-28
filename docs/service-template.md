# Service design template

Copy this into a new service's README before implementing its first command.
Replace the placeholders with concrete decisions. Follow the
[architecture proposal](../PROPOSAL.md) and the mandatory
[repository coding specification](../AGENTS.md).

## Purpose and callers

- **Service name** — `<package>`
- **Responsibility** — What decision does this service own?
- **Boundary** — Which facts does it own, and which arrive by public ID?
- **First call** — Show a caller invoking one typed method from `public.py`.
  Include the expected result, missing result and failures.

## Dependencies

| Provider | Public operation | Reason for the edge | Behavior if unavailable |
| --- | --- | --- | --- |
| `<provider>` | `<operation>` | Which fact or decision is needed? | Which work must stop? |

Register direct providers in the application graph. Include dependencies
passed through constructors. Check whether a provider already depends on
this service transitively. Record any independently committed work.

## Aggregate design

Repeat this section for each independent consistency boundary.

| Question | Decision |
| --- | --- |
| What is the root and how is it identified? | `<root>`, `<public ID or unique key>` |
| Which children can change only through the root? | `<owned state>` |
| How does the root share its session? | `<collection, root constructor and bound children>` |
| Which outcomes call `await root.save()`? | `<successful and rejected outcomes that must persist>` |
| What must remain true across concurrent writers? | `<invariant>` |
| How does the root change state? | `<current state, operation, next state>` |
| How does storage enforce that rule? | `<constraint, lock or conditional update>` |
| What happens on a retry or stale revision? | `<observable outcome>` |

## Command and query contract

| Operation | Actor and resource | Decision required | Result | What commits on rejection? |
| --- | --- | --- | --- | --- |
| `<command>` | `<trusted source>` | `<action>` | `<result>` | `<specific writes or none>` |
| `<query>` | `<trusted source>` | `<visibility rule>` | `<projection>` | `<specific writes or none>` |

Describe how a new object is authorized before it has an ID, how lists are
filtered before counting, and when a decision can become stale. For public
operations, document why the caller can be anonymous and what prevents abuse.

## PostgreSQL design

| Decision | Service-specific detail |
| --- | --- |
| Schema and setting | `<service>_schema`, `<SERVICE>_SCHEMA` |
| Tables and identity | `<entities>_table`, internal `<entity>_pk`, public `<entity>_id` where needed |
| Ownership and invariants | `<foreign keys, constraints, indexes and deletion behavior>` |
| Projections and transitions | `<purpose>_view`, `<operation>_function` where needed |

## Implementation order

1. Write a service-level example with injected ports. Include a rejected call.
2. Define the root protocol and collection ABC under `server/ports/`.
   Expose the smallest caller-facing interface in `public.py`. Annotate
   inputs and trailing return types throughout, including tests and fixtures.
3. Implement the use case in `server/services/`. Keep HTTP and SQL out.
   Call the root's `save()` explicitly for the outcomes listed above.
4. Mirror the ports in `server/adapters/` with ordinary classes and typed
   constructors. No dataclasses. Build each Core `query` or `command`
   before execution. Keep `init.sql` and `server/adapters/tables.py` aligned.
5. Wire dependencies in `application/`. Add controllers only for the
   transports needed. Document HTTP outcomes and update generated types
   when JSON changes.
6. Run the [PostgreSQL fixtures](../AGENTS.md#development-tests) against
   a dedicated test database. Verify schema creation and teardown, real
   root saves under savepoints, rollback and concurrent writes. Check port
   signatures and behavior, provider failure and direct invocation without
   a controller. Record the test commands here.

## Worked example for the first authorization adapter

An access grant has one subject, one action and one resource. The operator
is the trusted caller changing a grant. The subject receives the permission.
The two identities remain distinct in the audit record.

| Given | Operation | Expected outcome |
| --- | --- | --- |
| No grant exists | Evaluate | Deny without creating a record. |
| No grant exists | Grant at revision 0 | Persist active revision 1 and one audit entry. |
| Active revision 1 | Grant at revision 1 | Return revision 1 without another transition. |
| Active revision 1 | Evaluate a different resource | Deny. |
| Active revision 1 | Revoke at revision 1 | Persist inactive revision 2 and the revocation entry together. |
| Inactive revision 2 | Replay grant at revision 1 | Reject stale input. Access remains denied. |
| Two writers use the same revision for a change | Race the conditional writes | At most one transition commits. |
| Audit persistence fails | Attempt a transition | Roll back both writes. |
| Decision provider fails | Invoke a protected operation | Report unavailability and perform no protected write. |

These cases define the local grant implementation. A replacement decision
provider must pass the caller-facing allow, deny and failure tests. It can
use a different administrative model and persistence scheme.
