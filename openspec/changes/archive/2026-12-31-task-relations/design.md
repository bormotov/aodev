# Design

## Context

Card IDs are global, but tool authorization follows the session's current project. Board reads use v1 and task-result-history uses v2 workflow writes. User and agent starts can overlap. A worker already identifies one unit of work and its immutable terminal result. A session alone cannot distinguish those workers.

## Goals / Non-Goals

Keep the relation graph on one board and keep work admission authoritative under concurrent updates. Use the existing approval channel and task context. Leave scheduling, automatic starts, OpenSpec operations, direct user link editing, type changes and new Run options outside this change.

## Decisions

### Store one fact and project both directions

Use opaque relation IDs and one canonical row with board, subject card, kind, object card, reason, creation time, optional origin session/message and applicable source worker/result. Obtain attribution from the current call. Check both endpoints against the same authorized project. Preserve origin identifiers through chat moves and deletion while filtering inaccessible chat references. Relation events do not create task-session associations.

| Subject B | Object A | B sees | A sees |
| --- | --- | --- | --- |
| derived_from | source | Derived from A | Produced B |
| depends_on | prerequisite | Depends on A | Blocks B |
| related_to | peer | Related to A | Related to B |

Canonicalize symmetric pairs by opaque ID and index both directions. Uniqueness uses kind, endpoints and, for provenance, the source occurrence. Distinct results may lead to the same task. Resolve a pending source via its worker when the result commits, preserving link ID. Use one identity for a worker and its resulting outcome. Keep direct card origins distinct. Duplicate adds preserve the original reason and emit no event. Unlink by ID protects a replacement from stale deletion. Resolve produced links at read time so historical summaries stay immutable.

### Authoritative graph and retries

Serialize graph changes and admissions in the store transaction for that board. Use the same policy in both stores. After authorization, check receipts before mutable preconditions. Bind creation replay to normalized initial links including reasons and original selectors. An identical retry cannot resurrect removed links. A new card can depend on existing cards but cannot make existing cards depend on it through the creation shortcut.

For proposed B depends_on A search from A following only dependency edges to B. Keep predecessors to reconstruct B → A → … → B, including B → B for self-reference. Validate before review and again under the commit guard. On commit conflict include the cycle when present. Check all direct prerequisite columns against the stable Done ID at every fresh admission before observable effects, including scenario setup. Finish and ongoing scenario continuation do not admit new workers. Reopening A affects fresh starts on B even if B is Done. If C depends only on a completed B, C stays unblocked.

Derive blockers on read from a consistent board snapshot. Batch endpoint reads and index incident edges. Persist no blocked column, cached readiness flag or cascaded status changes. A dependency change affects readiness even when no card fields change.

### HTTP and tools

Advertise task-relations only with task-result-history and project-board-edit-approval. Extend board and card read shapes with optional relations and blockers, populated on supporting reads. Each link carries ID, kind, direction, reason, creation metadata, authorized origin and optional source selectors plus a shallow peer projection. Use ID, title and column ID for peer references. Group Produced by source result ID in the client. Support HTTP 409 board_dependency_blocked with blockers on v2 Take, Run and Take into chat. Preserve legacy v1 retirement, receipt behavior and old server fallback. A cycle is a structured board_dependency_cycle tool error with an ordered cycle array of IDs and titles. Include the same diagnostic on approval-time conflicts. Document errors and serialized examples in the contract.

Use existing session turns and approval answers for writes. A public arbitrary link write route would bypass the selected review model. Add strict tool inputs as follows.

- project_board_add accepts optional relations relative to the new card. Each entry contains kind, target_card_id, reason and optionally source_result_id or source_worker_id on derived_from.
- project_board_link accepts card_id and one relation using the same orientation. project_board_unlink accepts relation_id and a nonblank reason for removal. Reject unknown fields and ambiguous selectors.
- project_board_inspect retains worker snapshot paging. Allow board filtering by stable column and ready, or a scoped card lookup with optional result ID. Validate incompatible modes. Ready means prerequisites satisfied, independent of roster or Run-specific checks.
- Add direct IDs, direction, kind and applicable source IDs to the fixed worker snapshot. Never auto-fetch peer text, even for a specific source result. Preserve existing own-history limits, explicit attachments, and literal user text.

### One-use relation review

Use an additive optional relation_preview on approval requests and corresponding pending and resolution payloads. Keep the existing board_card_edit preview shape intact. Reuse the authenticated approval answer with matching preview_id and allow_once or denial. A generic approval without the exact preview fails closed. Persist and recover pending proposals and terminal decisions. Show the server-built comparison with named endpoints, rationale, provenance and blocking effect in chat. Keep ordinary edit and relation previews mutually exclusive. Exclude protected operations from reusable grants and from contexts without direct review.

Bind both endpoint revisions, link identity and exact proposed values to the actor and call. Recheck graph invariants even if another transaction changed a distant edge. Consume the decision and apply the operation atomically. Denial, interruption and stale input leave the graph untouched. Do not hold a transaction across user interaction.

### Both board views

Share relation rendering and stable partitioning within each column. Put a lock and comma-separated links to every unresolved blocker outside collapsed details. Allow wrapping. Keep normal action eligibility and Finish. Use existing scoped card routes and restore navigation on Back. Refresh via board.updated and on admission conflict. Show only matching outputs in each result. Keep explanations accessible by keyboard. Offer review in chat without adding a manual relation editor.

## Risks / Trade-offs

- Concurrent opposite edges can pass independent previews. Serialize final checks and test a longer cycle with disjoint endpoints.
- A malformed or unavailable target could disclose another board. Resolve authorization before any graph diagnostics.
- Repeated result origins can clutter cards. Group by peer in Links while preserving distinct result references and precise unlink targets.
- Older clients may offer a now-blocked action. The server still refuses it and the preview ID prevents blind approvals.

## Migration Plan

Extend session SQLite schema 52 to 53 if still next at implementation. Preserve rows, active work, pending edits and receipts. Existing cards and snapshots have no links. Keep legacy creation retries equivalent to an empty list. No memory schema change. Verify WAL-consistent backup, fresh and populated upgrades, retry, reopen and newer-schema refusal. Roll back with the service stopped and restore the verified original backup with matching code. Document loss of later writes. Release the capability only once storage, checks, previews and tools are complete.
