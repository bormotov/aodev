# Proposal

## Why

A task may span manual work, multiple chats and parallel scenario runs. A single taker and a Done flag cannot show who is still working, what each contributor achieved or what the next contributor should know.

## What Changes

- Track active work as a list on the card. Derive the count from that list. Each accepted Take, Take into chat or Run starts work in any column. One group launch counts once.
- Append an immutable BoardResult on completion, failure or cancellation. Remove only the matching worker. Move to Done only when the last worker reports success. Show In progress cards without workers as stalled.
- Give later work the current task brief and a fixed chronological snapshot of prior summaries, including errors and cancellations. Keep full scenario documents available separately.
- Require a summary in the human Finish dialog and agent finish tool. Publish scenario summaries with existing documents and keep unsuccessful outcomes separate from attachable documents.
- **BREAKING** Version the four workflow writes together on supporting servers. Update generated clients, tools and Skills. Keep old-server support and existing read representations compatible.
- Exclude separate attempt entities, stored counters, a fourth column, automatic stall recovery, manual release and bulk history management.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `project-kanban-board` — repeatable starts, active workers, terminal outcomes, context and agent guidance.
- `task-session-links` — start work on every accepted Take into chat while retaining literal messages and link identity.
- `scenario-runs` — automatic completion summaries and unsuccessful outcomes for Ideas, Review and Debate.
- `session-storage` — atomic lifecycle, migration, replay and context snapshots.
- `http-api-contract` — negotiated workflow commands, card fields and history reads.
- `api-conformance` — verify lifecycle, concurrency and compatibility over HTTP.
- `webui` — shared Finish dialog, worker indicators and expandable results on both boards.

## Impact

OpenAPI, HTTP fixtures, Python core, session stores and migration, server runtime, board tools and packaged Skills, WebUI client and both board views. Reuse BoardResult, current turn and launch IDs, and board.updated. No new dependency, memory database change or Rust implementation.
