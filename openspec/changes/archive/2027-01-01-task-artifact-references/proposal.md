# Proposal

## Why

A board task may need a specific design or plan section, and its result may produce an OpenSpec change used by several later tasks. Users need to follow these references in both directions and still find the intended documents after archival.

## What Changes

- Let agents attach OpenSpec inputs to a card and publish outputs with a specific worker's result. Keep output membership and summaries immutable. Include references only in work context.
- Add project_board_attach and project_board_detach and extend board creation, inspection, take and finish. Require exact one-use user review for detaching an input. Update bundled board Skills.
- Display grouped Artifacts on both boards and output links inside each result. Show linked tasks with Input and Result roles in both OpenSpec views.
- Reconcile stored destinations after archival, including external moves and name reuse. Keep uncertain links visible without guessing or mutating historical content.
- Keep user creation and Finish forms unchanged. Defer project_openspec_read, aodev-opsx-* wrappers, current specification browsing, other artifact kinds and clipboard recovery.

## Capabilities

### New Capabilities

- `task-artifact-references` — project-bound input and output references, agent operations, review, archive reconciliation and bidirectional navigation.

### Modified Capabilities

- `project-kanban-board` — include artifact references in the fixed starting context and support artifact outputs on agent Finish.

## Impact

Additive HTTP schemas, capability and reverse lookup, approval events and conformance fixtures. Python domain, session stores and migration, OpenSpec observer and reader integration, runtime tools and packaged Skills. Generated WebUI client, board cards, results, OpenSpec views, inline review, tests and docs. No new dependency, memory database change, upstream OpenSpec modification or Rust implementation.
