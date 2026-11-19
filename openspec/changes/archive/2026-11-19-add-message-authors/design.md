# Design

## Context

See the proposal for motivation. The typed transcript uses separate user, assistant, and tool values. Prompt-only system values are constructed for inference. The HTTP handler prepares turn input, and the runner currently reconstructs that message before storing it. The loop creates assistant and tool messages in both client and native tool modes. The native executor also generates error text that the backend consumes as a tool response. SQLite schema version 3 already stores typed content, and the session response mapper receives the full session for each create, list, get, and update result.

## Goals / Non-Goals

**Goals**

- Assign identity at the point that knows the producer and carry it through storage, events, and serialization.
- Keep the shared contract independent of one deployment's authentication, storage, or tool registry.

**Non-Goals**

- Account management, new tool integrations, and changes to transcript rendering in the browser remain separate work.

## Decisions

### Resolve identities at the producing boundary

Use an immutable domain identity with a string kind and opaque id. Put it on the three transcript message types. Keep prompt-only system instructions and inference provider payloads on their existing paths. Author identity is transcript metadata and does not become model input.

Use one local human id, such as `local-human`, shared by the request identity resolver, CLI, and migration. Resolve it after authentication for protected routes, including the existing auth-disabled mode. Keep the viewer label absent until the system knows a display name. Preserve the prepared author when the turn runner creates the durable user message. The string-input loop path used by the CLI supplies the same local identity. Use the stored agent snapshot's id for assistant messages. A turn-specific change in backend or step budget leaves agent identity intact. For older sessions the runner's existing default agent can identify newly produced assistant messages.

Resolve tool authors from the registry entry actually invoked. Carry that identity alongside the invocation outcome in both execution modes so call aliases and provider-reported names cannot select the author. A stable registry identity can use a canonical encoding of source type, source instance, and producer key converted to a bounded opaque ID within the existing API alphabet. The producer key for an agent-backed tool is the executing agent's stable id, independent of its advertised alias, and the resulting identity has kind `tool` in that context. No new agent or MCP integration is needed to exercise this mapping. An in-process registration can supply test source identities; built-in registrations and migration use the same built-in identity constructor.

Keep native callback error text and its call association for compatibility. Attribute synthesized error text to the native executor as the internal tool-result producer, with a reserved source-qualified identity. Successful tool output and error content actually returned by a tool keep that tool's identity. Rejected or aborted callbacks that never became transcript messages require no new append. Failure and cancellation leave the authors of committed messages intact.

### Reuse response mappers and derive participants from complete history

Add identity and participant definitions to OpenAPI and shared JSON Schema, using an open string for kind and documenting known values. Reuse the author schema across all three message variants and embedded event messages. Apply the new required response fields to current schemas and examples while retaining request and event shapes. Clients following the v1 rule for additive response fields can continue to consume the API. Consumers that validate responses against older closed schemas need current schemas.

Register `getMe` as a protected operation through the existing route and middleware path. Keep the viewer body to its participant fields. Derive the participant list at read time from the full session already supplied to the mapper. Put the configured agent first when present, then distinct authors in transcript order, keyed by `(kind, id)`. Use the snapshot's known agent name and available stable producer labels, with the label omitted when unavailable. This needs no membership table and no traversal of API message pages. If session listings later stop loading full transcripts, a distinct-author projection can supply the same result.

### Backfill authors in an ordered SQLite migration

Use the existing verified SQLite backup mechanism for file-backed databases at supported prior versions. Take one pre-upgrade backup for the starting version, including when older migrations also run. Run the author backfill after typed content conversion in the same upgrade transaction. Persist the kind and id with each message, require them after conversion, and update both full-history and paged readers. Apply the same author requirement to the in-memory store.

Read the stored agent id when recoverable. Resolve historical tool results against the nearest preceding matching assistant call in the same session. Use its recorded tool name under the built-in source. For an assistant with no recoverable agent or a tool result with no recoverable call, use a reserved stable identity with kind `unknown` and a distinct id for each legacy source category. This keeps unresolvable history visible and distinguishes those rows from known producers. Preserve typed parts, generation metadata, call ids, and message ordering.

### Use the same identities in CLI output

Use a known participant label in text and Markdown, with kind and id as a fallback. Keep the existing tool-call display and reasoning controls in text. Use the authored message DTO for JSON views and exports.

## Risks / Trade-offs

- Historical tool provenance is approximate → Attribute recoverable historical results to the built-in source and mark unresolved authors explicitly.
- Participant lists can grow with the number of distinct tools → Deduplicate by identity and keep kind available for client filtering.
- Token rotation must preserve authorship continuity → Keep the local id separate from credentials.
- Accounts will require ownership migration → Document how the implicit local author's history can be reassigned when the first real owner is established.

## Migration Plan

Open a supported database with the upgraded server or CLI to take a WAL-consistent, integrity-checked backup named `<database>.bak-<starting version>`, then apply the migration. Abort on backup or migration failure and preserve the original schema and history. Keep any existing backup intact. On rollback, stop all database users and restore the verified pre-upgrade backup with matching older code. New databases and ephemeral stores start with authored messages.
