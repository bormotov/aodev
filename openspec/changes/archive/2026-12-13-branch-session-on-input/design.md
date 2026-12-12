# Design

## Context

SQLite orders messages within a session. The existing structured-input path also stores a turn-keyed checkpoint containing the request, actor, call ID, guarded history position and versioned continuation. Session commands, compaction and session events have their own persisted positions. A transcript copy alone cannot resume a suspended call.

## Goals / Non-Goals

Support the current writable composer or pending question form, including after restart. Historical branch selection is deferred. Scope this change to interactive HTTP sessions and their WebUI.

## Decisions

1. Add an optional session-branching capability and an authenticated branch submission under the source session. Use a strict discriminated body for text or a structured answer, an opaque operation ID and the expected current boundary (including the source request and turn for a form). Return the new session and independently allocated turn. Reuse checks for sending input, project visibility and intended actor.
2. Persist an immutable edge with parent, relation kind and boundary. Compose the parent's visible prefix with the local suffix. Capture bounded positions for transcript messages and separately ordered historical records in one transaction. Retain stable message identities, tool-call pairing and cursor order. Inherit applicable compaction state at the boundary. Later compaction, pending operations and queued deliveries are local to their owners. Branch creation carries the source's project/workspace and agent binding through normal configuration resolution. A branch of a branch follows its own cut on each edge.
3. Reserve the child turn, operation receipt and first input atomically. For a form, instantiate a branch-owned continuation from the authorized pending checkpoint, remap session/turn/request references and preserve the inherited call linkage, execution progress and remaining step budget. Validate against the composed history length. Commit the answer through the branch checkpoint. Schedule only after commit, with restart recovery for committed work. The existing checkpoint stores the step count and limit but discards the remaining calls, and its history guard expects the assistant message to be last. Extend the shared checkpoint to store the ordered, unexecuted calls and turn-local working directory privately and validate the calling assistant message even when completed sibling results follow it. Both ordinary and branched answers resume those calls before requesting another model completion. Existing checkpoints without a saved batch retain their current resume behavior.
4. Scope receipts to actor, source and operation ID with payload equality. After authorization look up completed retries before checking current eligibility. This covers a lost response followed by a change in the source. Recheck concurrent source transitions at commit.
5. Extend deleteSession with a protected recursive path. Return an authorized subtree preview and an opaque confirmation value tied to membership. Within one write transaction recheck membership, access and all busy checks before bottom-up deletion. Reuse existing session cleanup for owned records, preserve independent project resources and durable memory. Keep the existing leaf path.

## Risks / Trade-offs

- Deep branch chains increase read cost. Index edges, compose bounded segments iteratively and test pagination across ancestor boundaries.
- A suspended tool invocation can include other completed calls. Rebind the saved execution cursor and test a multi-call turn with observable side effects.
- Inherited history can contain permission-filtered events. Apply existing read rules at resolution time and test loss of access.

## Migration Plan

Introduce a versioned session migration with indexed edges and receipts. Existing sessions are roots. Upgrade under the repository's verified backup procedure. Enable the capability after store and runner support are available. Roll back with the matching prior binary and verified pre-upgrade database, accounting for subsequent writes.
