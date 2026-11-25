# Design

## Context

The HTTP handlers currently pass caller-supplied scope directly to the store. The internal session write helper can override its own derived scope, and the turn loop joins recalled text into a system message. SQLite already serializes writes with `BEGIN IMMEDIATE`, and turn recall already resolves project, workspace, agent and user context. The [proposal](proposal.md) describes the behavior change.

## Goals / Non-Goals

- Give the server, CLI and future memory consumers one asynchronous service for policy, with persistence adapters behind it.
- Make duplicate lookup and insertion a single storage operation, including across server and CLI processes.
- Preserve the original stored records and provide a shared renderer that future model-facing consumers can use. Implement the renderer for existing recall in this change. Digest production and memory tools are separate work.

## Decisions

### Resolve write provenance at the trusted boundary

Define the caller payload as text and optional metadata for add, and text or metadata for edit. Runtime adapters resolve context before invoking the memory service. A session-targeted HTTP request identifies the session in the URL. The server loads that session through its existing access path and uses the persisted agent reference, stored project, project owner workspace and authenticated viewer identity. A turn-originated write path can use the already resolved session and persisted user message author. Projectless session writes use the active configured workspace as source when available. A direct HTTP write uses the resolved viewer and active configured workspace when available, leaving session, project and agent absent.

The service maps the stored project to the scope binding or uses system scope, and captures source IDs and UTC creation time through a trusted clock. Updates set their own harness update time and keep the original provenance. The existing read selectors remain useful for querying and never feed the write context. A scope field in the write body, or a separate caller-supplied scope selector, would let input steer policy. Free-form metadata remains available for application data and is excluded from authoritative source labels.

Wire the service into server handlers and the CLI and server runtime composition. Keep storage adapters internal to the service and preserve the backing implementation's recall author identity, exact-scope support, and diagnostics. Route get, list, search, delete and statistics through the same service. Turn recall continues to use its existing query context and rights.

### Decide duplicate handling inside the insert transaction

Use an exact text comparison with SQLite binary collation, a null-safe comparison for scope bindings, an active-row predicate, and deterministic creation-time and ID ordering. Run lookup and conditional insert on one connection inside the existing write transaction. Return an explicit created flag alongside the record for HTTP status mapping. This avoids a race inherent in a service-level lookup followed by a separate insert. A unique active-row constraint would require reconciling old duplicates and would impose new rules on edits. Existing duplicate rows and text edits remain supported. An add uses the deterministic winner if matches already exist.

Extend the memory SQLite schema for workspace, project and user provenance with nullable columns, preserving prior source values and all record identities. Keep existing FTS triggers and ranking behavior. Implement matching add semantics for any writable test or alternate adapter used by the service. Keep ephemeral and conformance recall deterministic.

### Render untrusted values through a shared formatter

Use a fixed harness-authored notice followed by a delimited JSON block with fixed keys for record identity, text, scope, creation time and source. Keep the record data on one physical line and use JSON escapes for line breaks, controls and structural characters in data values, including characters used by the block delimiters and backend role or control markers. Review provider rendering as part of the change and cover the adapters used by recall. The formatter returns text for the existing recall system message. Prompt composition, event authorship and memory read DTOs retain their existing roles. Simply prefixing raw text with a warning would leave delimiters and provider marker strings in recalled values.

### Introduce the new contract at the Memory write boundary

Keep the OpenAPI default server at `/v1` and use an operation-level `/v2` server for the new writes. Give the v2 operations distinct operation IDs and strict schemas. Document the retired operations under explicit `/v1/...` path keys with a root server override so both versions have distinct OpenAPI operation slots. Move POST and PATCH consumers to the versioned operations and publish the `memory-write-v2` capability via existing discovery. Retire the original POST and PATCH with authenticated `410` problems at the same cutover. V1 reads and soft deletion address the same store. A parallel legacy write implementation would still allow caller-controlled scope.

## Risks / Trade-offs

- A shared SQLite file can receive writes from several runtime processes. Test atomicity with independent connections to the same file and expose duplicate reuse as a distinct success outcome.
- Existing provenance is incomplete. Preserve recorded values and leave new dimensions absent in historical rows until they are available on new writes.
- Escaping protects prompt structure. Models may still interpret instruction-like prose semantically, so the trusted notice and data framing both remain necessary.
- Generated clients and SPA routing currently assume `/v1`. Verify operation-level server information, actual request URLs, bearer middleware, and exclusion of v2 URLs from static fallback.

## Migration Plan

Version the standalone memory database schema and use a verified consistent backup before upgrading an existing file. Apply the schema migration atomically and preserve the original memory store, including retained deletions and duplicate rows. Validate search and repeat the open against the migrated file. Roll out the v2 routes, v1 retirement responses and capability together. Document operation replacements and the write payload change. Restore the backup with matching older code for rollback, with the understood loss of writes made after upgrade.
