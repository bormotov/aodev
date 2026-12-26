# Design

## Context

Board runs already commit the session, first message, initial turn, launch digest, history and event together. SQLite checks four task types in both card and run tables. The group queue permits one row per message and participant. The normal participant view hides peers on the current input but retains the acting agent's own exchange. Replaying that history during scoring would compromise blind review.

## Goals / Non-Goals

Keep the server authoritative for visibility, scheduling, aggregation and publication. Preserve one active turn per session and a single literal card description. Keep the WebUI reconnectable using HTTP. Avoid a configurable workflow language, a second launch mode field, background resumption or a separate inference service.

## Decisions

### Contract and compatibility

Extend the board contract behind `scenario-runs-ideas`. Keep the existing run POST and response IDs. Add optional strict `max_proposals` (Ideas only, integer 1–10, default 3) and `input_result_id` (one opaque reference for any type). Ten bounds the list at forty originals. Enforce the group roster before admission. Preserve legacy request digests when new fields are unused. Normalize defaults for Ideas and check authorized replay before resolving new input. Keep existing 400 validation, 404 unavailable and 409 conflict semantics.

Expose an optional scenario snapshot on Session with the initiating message ID, phase, settled/total counts, failure count, status and optional result ID. Poll while active and refresh on reconnect or cancellation. This avoids adding a second streaming protocol. Use cancelMessageTurns for Stop even between phases. Add status and result references to card history and authorized GET collection/detail under the project board's /results. The collection lists completed results with source card, launch and date for the picker. Detail returns the immutable structured document. Verify access on every read. Treat unavailable and foreign IDs alike.

### Scheduling and isolation

Use a fixed server phase table describing actors, allowed context, response validator and exit condition. Core owns pure validation and aggregation. The server coordinates existing backend calls and store transitions. Branch at create_board_run and activate_board_run. Reuse group admission for proposals, then enqueue only the current phase after the preceding queue drains. This avoids colliding with the queue uniqueness constraint. Record phase and distinct turn IDs against the same input. Hold the busy guard and defer external deliveries through publication.

Run proposers in membership order. Use the first successful proposer's backend for one isolated grouping turn, then score in membership order for eligible voters, including failed proposers. Count each settled turn once, including failures. Grouping and code publication each count as one step. Skip empty electorates. Stop current closes one turn using its failure path. Stop all, restart and publication compete through guarded durable transitions. Reject late writes, close active and pending turns and release the session once. A committed result wins over a later stop.

Build fresh, tool-free inference requests for each phase with the relevant actor settings. No transcript replay, shared model conversation, participant roster or peer memory. Proposers receive the brief and optional input. Grouping sees only randomized opaque IDs and anonymous texts. Scorers receive the brief, optional input and shuffled eligible options with fresh IDs and distinct text variants. Strip explicit attribution and known participant labels from review copies. Reject blank redacted proposals. Keep originals private. Exclude intermediate payloads from public messages, token streams, logs, context inspection and error details.

### Validation and result construction

Parse bounded structured responses. Accept arrays of proposal strings, arrays of nonempty ID groups, and ballots of option ID, score and optional objection. Reject malformed participant responses independently. Validate exact coverage for grouping and ballots. A partition failure yields singleton options with a warning. Select the first original in stable membership and submission order as the display text. Keep every variant and author. Use membership identity throughout, including repeated agent IDs.

Compute means as exact sums divided by counts and rank before display rounding. Assign one plus the number of strictly higher scored options. Persist stable option IDs for tie ordering. Show all objections tied at the lowest score among votes with objections, otherwise indicate none. Render directly from validated data to prevent model changes to rankings. Distinguish no eligible voters from missing ballots.

### Storage and reuse

Keep phase state and the final document keyed to the project, card and launch. Store transient responses separately from visible turns and discard private working data on termination. Commit the result, completion and board update together. Include author display names and IDs at launch so chat deletion cannot erase attribution. Resolve a selected document in the target admission transaction and store a separate immutable input snapshot. Include it as quoted data in initial execution contexts. Never replay the source session or recursively embed its attachments. Board disablement suspends board access and project deletion removes results.

## Risks / Trade-offs

- Semantic grouping errors → preserve every original for inspection. Structural checks cannot prove equivalence.
- Text may reveal authors through style or content → remove labels and metadata and document the limits of anonymity.
- Sparse votes → show counts and ranges, with no synthetic zeroes. Two coauthors can leave an option unscored.
- Older clients may assume a closed task type list → test unknown-type rendering and disable unsupported launches. Deploy tolerant readers before enabling writes.

## Migration Plan

Use a versioned SQLite migration to rebuild affected tables with widened checks, preserving original creation types, foreign keys, indexes, digests and history. Add run state, result and input storage without synthesizing old documents. Test upgrades with disabled boards and deleted chats. Deploy contract and readers before enabling launches. For rollback block new Ideas writes, interrupt unfinished work and retain compatible readers. Restore a pre-upgrade backup before running a binary that cannot read the new schema.
