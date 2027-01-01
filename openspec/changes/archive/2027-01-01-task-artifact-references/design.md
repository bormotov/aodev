# Design

## Context

OpenSpecReference already addresses current and archived changes, artifacts, named deltas and Tasks sections. The scoped resolver checks a target and can list archive candidates by former name and creation day. Its reads are side-effect free. The turn observer records openspec.updated for detected tree changes, while external moves can occur without an event. Board workers have fixed context and immutable results. Relation removal already uses a durable one-use preview.

## Goals / Non-Goals

Store only typed references and provenance. Keep ordinary board operations independent of the availability of OpenSpec. Preserve the distinction between input material, published outputs and scenario document attachments. Defer user editing, cross-project references, non-OpenSpec providers, project_openspec_read, aodev-opsx-* Skills and repair of copied URLs. No new approval for adding links or automatically following verified archival.

## Decisions

### One association and two directions

Store an association in the session store with opaque id, project and card IDs, optional result ID, kind, original and effective OpenSpecReference, created_at, declared change creation date when known, optional nonblank reason and origin session/message when available. A null result identifies an input. Enforce that an output's result belongs to the same project and card. Keep stable IDs through archive resolution. No document bodies, filesystem paths, duplicate reverse rows or separate OpenSpec registry.

Index by owner and by project, namespace and change. Build reverse reads from the same associations in a consistent projection. Group by card ID, collecting both roles and distinct result IDs across all selectors. Only include links whose change identity is established. A known change with a missing section can still point back to the card. Uncertain change identity cannot. Keep same-titled cards distinct.

Deduplicate by owner and canonical destination including selectors and occurrence. Repeating an input does not overwrite its reason. A recreated active name must not collide with a previous occurrence. Reconcile before attachment and reject ambiguous collisions rather than merging two occurrences. Preserve immutable ownership and provenance separately from the mutable archival locator.

### HTTP boundary

Advertise task-artifact-references only with the prerequisites in the delta. Extend v1 board and card read projections with input_artifacts and card result projections with output_artifacts, including nested results where applicable. Use arrays, empty for supported owners with no links and optional for older servers. Each entry contains id, kind, reference, created_at, optional change_created, reason, accessible origin IDs, optional section heading and status (available, unavailable, ambiguous). Use the existing archived flag for presentation. Do not expose candidate paths or arbitrary document bodies.

Add authenticated GET /v1/workspaces/{workspace_id}/projects/{project_id}/board/openspec/tasks as listProjectBoardOpenSpecTasks. Require change and archived as exact selectors. Return items with card_id, title, column_id, roles (input, result) and result_ids. Use the established project, board and OpenSpec gates before returning matches. Return empty items for an eligible unlinked change. Apply existing not-found and compatibility Problems for invalid or unavailable resources. Gate client reads independently so an unavailable board does not block the document.

Keep human creation and Finish requests strict and unchanged. Use existing agent turns and approval answers for mutations. Extend approval requests, pending reads, decisions and relevant SSE shapes with a mutually exclusive artifact_preview and terminal artifact_outcome following relation review conventions. Document examples and error semantics before regenerating clients.

### Tools and atomicity

Use the same validated item shape across writes. For example

    {"kind":"openspec","reference":{"change":"task-relations","archived":false,"artifact":"tasks","section":"2"},"reason":"Implement storage"}

- project_board_add accepts optional artifacts for new inputs alongside existing relations.
- project_board_attach takes card_id and one artifact item. It is additive and never edits a prior result.
- project_board_finish accepts optional artifacts for the exact eligible worker's new result. Keep its summary mandatory.
- project_board_detach takes card_id, artifact_id and nonblank reason. It targets only an input and requires an interactive review channel. Permit removal of a broken input using its stored identity.
- project_board_inspect returns current references and statuses for cards and scoped results. project_board_take returns the admission snapshot. Preserve ready filters and historical paging.

Derive project, membership and origin from the turn. Reject unknown fields, selector mismatches and inaccessible targets. Resolve every requested destination through the same eligible reader before a fresh write. Do not hold a database transaction during filesystem traversal or user review. Recheck scope, ownership, eligible worker, receipts and relevant revisions in the commit guard. A file moved after validation is handled by reconciliation. Creation with links and Finish with outputs each commit once with their existing associations, worker transition and one board.updated. No partial writes.

Check authorized receipts before revalidating mutable files. Bind original normalized arguments including reasons and selectors to existing creation and Finish keys. Absence and an empty list retain legacy behavior. Deduplicate repeated tool calls by existing call identity so a replay cannot undo a later detachment. Keep link IDs stable across locator changes.

### One-use removal

Bind the prepared preview to the session, participant, turn, call, canonical tool, project, card revision, link ID, exact displayed target, original reason and proposed removal reason. Persist before notification. Show both the change and specific selector, including archive state. The authenticated user decides via preview_id and allow_once or deny. Reject replacement payloads and session-wide grants. Recheck link and destination version at acceptance, including an intervening archive. Denial, interruption, stale state or lost access writes nothing. Duplicate answers return the existing resolution. Preserve generic, edit and relation review behavior.

### Archive reconciliation

Use the existing resolver for exact targets and candidate discovery. Keep reconciliation in the board service. The resolver never reads or writes board associations. Trigger a project-scoped pass when the OpenSpec observer records a change. Also check on board artifact access, reverse navigation and before attaching a reused name, including after a cold start. Batch by distinct change and selector. Do not scan archives once per card or introduce a polling service.

1. For a new current link capture the declared created date, server link time and the set of same-name archive entries already present, even those without board links. This small per-link baseline prevents an old unreferenced archive from becoming a false match. Exact archived links require no baseline.
2. Compare current identity and new archive candidates against the original name, baseline, known creation days and prior confirmed bindings. An existing active name alone cannot establish continuity after a new namesake appears in the archive. A known prior occurrence may exclude a candidate only when it is demonstrably different. Many links can point to the same archive.
3. Use link time and calendar evidence only where order is reliable. A day prefix is the archive day, not the creation day. Do not infer sub-day order from dates, use modification time as identity or choose the latest candidate. For example, if two links record distinct creation days and two newly archived namesakes match those days, map each cohort separately. Equal or incomplete evidence leaves ambiguous links unresolved.
4. Establish change identity before checking artifact availability. On a unique verified move retain all selectors and update all affected owners in one conditional batch. An absent section remains unavailable on that archive. A fixed archived reference never redirects to Current. Temporary CLI or access failure preserves stored evidence. Retry on subsequent observations. Revalidate externally changed targets against the existing safe reader.
5. Project the verified destination for reads and persist observed moves through a separate idempotent reconciliation transaction. Guard against concurrent deletion, replacement and stale observations. Never resurrect removed links. Emit one board.updated per effective batch, none for a repeat or transient read problem. Do not write openspec.updated in response to a board mutation.

### Context and presentation

Capture a compact copy of input references and outputs on included historical results at admission. Preserve chronological paging, existing context limits, explicit scenario attachments and literal first messages, including task-run-skill. Keep original snapshots on replay. Live inspection supplies current destinations. Agents can reuse references without automatic access to their content.

Share grouping, document icons, visible archive and availability indicators, accessible descriptions and typed route helpers across both boards. Keep Inputs under Artifacts and outputs under their result. Use actual section headings when available, with selector fallback. Do not generate a clickable wrong destination. Display a collapsible linked-task group on current and archived OpenSpec details with localized Input and Result labels, title and current state. Navigate to the card in the same context. Refresh reverse data on board.updated, artifact queries on openspec.updated and both on relevant manual refreshes. Keep disabled or older hosts usable.

## Risks / Trade-offs

- Name and date evidence cannot establish every manual rename or same-day replacement. Prefer an explicit unresolved state over a fabricated association.
- Disk and database changes cannot share a transaction. Validate fresh writes, then use guarded, repeatable reconciliation. Keep timeouts and missing files local to affected references.
- Backlinks could reveal hidden tasks. Require independent access to both features and filter origin IDs. Never use the originating session's new project for lookup.

## Migration Plan

Extend the session SQLite schema with versions 56 and 57 after the loaded Skill migration at version 55. Existing tasks, results and work snapshots have empty artifact sets. Preserve old receipt fingerprints, pending reviews and scenario documents. Apply the ordered upgrade with a verified WAL-consistent backup. Test fresh and populated upgrades, failure and retry, reopen and newer-version refusal. Roll back with the service stopped and restore the verified original backup with matching code. Document the loss of subsequent writes and that OpenSpec files are unaffected.
