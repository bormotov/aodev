# Design

## Context

The Python stores already persist `Agent` and expose `create_for_agent`, which checks archival and captures configuration in the same write operation as session creation. They currently lack Agent pagination and name conflict checks. The HTTP handler accepts inline `backend_id`, `system_prompt`, `max_steps`, and `title`, with defaults for the prompt and step limit. The OpenAPI inline shape currently requires `system_prompt`, omits `title`, and, like the handler, omits `model`. The session serializer writes an immutable `agent` snapshot and may return null for historical rows without a usable snapshot.

## Goals / Non-Goals

**Goals**

- Reuse persisted identities and snapshots, the existing bearer flow and Problem shape, and the project's contract-first generation and test workflow.
- Make managed writes and session selection consistent across concurrent requests and store implementations.

**Non-Goals**

- Keep provider routing, model loading, project metadata, and CLI workflows outside this design. See [the proposal](proposal.md) for feature scope.

## Decisions

### Add the v1 resource and keep both session creation forms

Define separate strict schemas for Agent creation, patch, response, and the two session creation bodies. Use an explicit `/archive` action to make the retained resource discoverable and the lifecycle intention clear. Keep `title` available on both session forms and preserve the server's empty-title behavior. Advertise `agents` through `getInfo` when the lifecycle and by-reference creation are both supported. Keep the session response additions optional in the shared schema for older implementations and require them behaviorally when `agents` is advertised.

Use `oneOf` for the request forms. An override interpretation would make an agent's named configuration depend on request-specific settings, so a mixed submission produces a validation error. The compatibility branch keeps the existing inline defaults and validation timing for backend availability. The brief lists `model` as legacy, so the proposal accepts it as a newly supported deprecated field and documents the difference from the current endpoint.

### Use the stored reference and captured configuration

Pass the existing startup model binding map to `create_for_agent`. An explicit model uses the backend's existing public model reference. Validation checks it against the selected backend's configured binding without loading a model or probing a provider. Keep the binding check at turn time so a later backend reconfiguration does not silently substitute another model. Continue using the current turn fallback for sessions without a historical snapshot.

Populate `agent_id` from the persisted reference on every session response and `model` from its stored snapshot. A live Agent lookup would change past responses after rename or archival. Preserve archived agents in reads and list pages so a reference remains resolvable. Use the durable reference in the session list filter and retain the original historical filter key as a match where it differs. Keep participant identities tied to the session and its history.

### Serialize managed mutations at the store boundary

Use the existing SQLite write transaction for read, merge, validation of current state and name conflicts, and replacement. Mirror the same atomicity in memory. Reuse the existing archived check in session creation and add a check inside managed PATCH, so an archive that commits first prevents a concurrent update. An HTTP-only read then write would allow two processes to claim the same name or patch stale values.

Use existing persisted IDs for keyset pagination so edits and archival cannot move a record across the cursor. Scope duplicate-name checks to managed creates and name changes. Compare trimmed names case-sensitively against other active agents. Historical duplicates remain readable and can be edited without renaming. Implicit inline provisioning retains its existing behavior, including an active successor after archival. A global unique index would conflict with historical names and automatic provisioning, so start with transaction-scoped checks against the existing records.

### Map errors at the HTTP boundary

Validate request shape before calling storage and map the store outcomes to the shared Problem codes. Duplicate names are `409 agent_name_conflict`, missing agents are `404 agent_not_found`, and archived agents are `409 agent_archived` for mutation or new session selection. A repeated archive succeeds. Leave provider readiness to the existing backend flow and keep prompt and model source values out of validation logs.

## Risks / Trade-offs

- Agent names are mutable and archived names can be reused. Clients can continue to resolve historical records by ID.
- Model references are scoped to their configured backend. A concrete captured binding can become unavailable after a backend configuration change. Existing backend failure behavior handles that case.
- Session clients that consume generated types need the additive fields and the documented null snapshot for unrecoverable history. Regenerate API types from the contract as part of implementation.

## Migration Plan

The design uses existing Agent storage and requires no data rewrite. Retain existing IDs, snapshots, archived state, and historical filter values. Deploy the contract and Python behavior together. Rolling back the application removes the new API surface while leaving persisted records and session snapshots readable by the previous Agent-aware build.
