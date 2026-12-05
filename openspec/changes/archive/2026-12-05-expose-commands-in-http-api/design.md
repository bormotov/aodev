# Design

## Context

The Python runner exposes a command service internally. It discovers live templates, starts a turn for an expansion, and stores terminal system outcomes. The current HTTP turn route bypasses that service. The session SSE route currently streams only committed change-plan transitions to the bound reviewer. SQLite stores command outcomes, compaction reservations, and change-plan events separately.

## Goals / Non-Goals

Use the existing harness for command resolution and execution. Give HTTP clients durable command receipts, progress, and history through a node-agnostic contract. Keep current turn and message read paths usable by existing clients. UI, CLI, and additional command providers are outside this design.

## Decisions

### Use a versioned input operation

Expose the catalog and structured invocation on `/v1/sessions/{session_id}/commands`, and invocation history on `/v1/sessions/{session_id}/commands/invocations`. Give `submitSessionInput` its own explicit `/v2/sessions/{session_id}/turns` OpenAPI path with an operation server of `/`. This lets the document describe both POST operations separately and preserves the existing relative path for generated clients. The existing `createTurn` contract accepts literal text and always returns a Turn on success, including conformance prompts such as `/slow`. A new version supports both the command parsing and the command receipt in the success schema.

The HTTP adapter shares request validation and ordinary turn admission with `createTurn`. For v2 shorthand, use the harness slash classifier, including one-pass escape handling. Both command entry points call the same dispatcher. Model overrides remain available for ordinary v2 submissions. Command inputs use the session's current agent settings. Use JSON request fields for names so nested names need no path escaping. Return the existing Turn shape for ordinary input, and a receipt with `kind`, `invocation_id`, `name`, and `source` for commands. A template receipt includes a Turn and its Location. A system receipt identifies the admitted action even if the worker finishes before the response arrives.

### Reuse live resolution and make admission durable

Derive catalog and invocation from the same command service and session authorization. Expose its origin as `source`, and derive public hints from the reserved action usage or the template's placeholder form. Use the same metadata projection for `help`. Keep raw arguments out of persistent command metadata and logs. Treat access-denied commands and unknown names alike at admission.

Prepare and validate before enqueueing. Admit a template through the existing runner with one transaction for the expanded user message, its provenance, the turn, and the invocation event. A failed admission leaves no partial transcript or event. Detached system workers publish an invocation at admission and commit one terminal outcome. For compaction, admit the invocation with the durable session reservation. Reuse the existing receipt and boundary publication logic, committing successful boundary publication with the terminal outcome. Use the same persistent exclusion for ordinary turn admissions and compaction so concurrent processes cannot both win. Recover interrupted accepted work as a safe terminal failure after ownership is confirmed abandoned, while preserving an already committed outcome and the existing memory receipt reuse on a fresh compact invocation.

### Extend session SSE and provide a durable recovery read

Use one ordered session event feed for change-plan and command events. Give it a shared monotonically increasing sequence, preserving existing hexadecimal change-plan event IDs through migration and assigning new events positions after those IDs. Keep existing SSE framing, heartbeat, retention, and cursor behavior. Use one read position across the feed so reconnecting cannot skip an event from either source. Make live and replay projections use current authorization for the session, bound reviewer, and result resource as applicable.

Use typed outcome payloads for help, search, and compact. Project historical outcomes through the same authorization checks as live events. Expose paginated invocation history independently of SSE retention and store only an optional provenance reference on the user message. System actions do not add transcript entries, and command provenance does not enter model context. Add a session event schema union while retaining the existing change-plan payloads.

## Risks / Trade-offs

- Live catalog entries can change between discovery and execution. Resolve again at admission and return the same not-found problem for an absent or inaccessible effective name.
- A crash can occur after saving memory and before publishing a compacted boundary. Use the existing memory receipt and persist the boundary with its successful terminal outcome.
- An open connection can outlive result access. Apply the same resource permission check on live delivery, retained replay, and history reads.

## Migration Plan

Add a session storage migration with the existing verified backup mechanism. Retain command outcome IDs and order, projecting older outcomes as terminal historical invocations with their recorded result status. Preserve change-plan replay positions and existing transcript IDs. Enable `session-commands` only when durable admission, recovery reads, and streaming are available. On rollback across the session schema change, stop the service and restore the verified pre-upgrade session database with matching older code. Restoring a backup discards later session writes. Preserve the memory store's existing receipt semantics and document any later memory writes left in place.
