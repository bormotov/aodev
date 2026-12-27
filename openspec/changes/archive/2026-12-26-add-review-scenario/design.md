# Design

## Context

Board launches derive behavior from task type and create membership IDs at admission. Repeated agent IDs are valid. The current Python runner, SQLite constraints, session polling and result renderer specialize in Ideas. The v1 result schema requires ranking fields even when a document has no scores.

## Goals / Non-Goals

Keep the server responsible for scheduling, authorship, validation and the final record. Preserve the existing board launch, message cancellation, history and attachment flows. Avoid a workflow engine, model-driven routing, a second run mode field or changes to the ordinary group queue.

## Decisions

### Admission and identity

Advertise `scenario-runs-review` alongside `project-board-runs` and `scenario-runs-ideas` so existing document operations are available. Extend the strict run request with Review-only `holder_index` (required zero-based roster position) and `max_rounds` (proposed integer 1–10, default 3 to bound inference cost). An agent ID would be ambiguous. Bind the index once to the created membership and snapshot display identities. Include the index and effective limit in Review replay comparison, preserving prior digests. Keep the description as revision zero and the literal first message. Any attached result is separate reference material.

### Fixed server loop

Use a Review runner alongside Ideas in the existing turn runner. Share the busy guard, backend invocation, cancellation and restart handling. Keep validators and result construction pure in core. Use fresh tool-free contexts with each membership's role instructions and bounded structured output. Treat document text as data. Pass only validated content between phases.

1. Each reviewer reads the same current draft, optional reference and their own prior threads. Collect new classified comments with server-issued IDs. Carry open blockers forward by ID. An empty list is valid. Discard a malformed submission as a unit. Fail the run if no reviewer returns valid input in a round to avoid reporting an unreviewed draft as clear.
2. Give the holder the draft, reference, new comments and carried blockers with prior answers. Require one answer per item and a complete nonblank replacement draft in one response. Allow unchanged text with explanations. Skip this turn for an empty batch. A closure during revision does not remove an answer obligation. Fail without publishing on invalid holder output.
3. Each author with open blockers checks their own answers against the revision and returns close or keep for each assigned ID. No new comments in this phase. Validate against the assigned snapshot. Invalid or absent decisions leave blockers open. Record individual reviewer failures for display.
4. Recheck committed decisions after the round. Publish if clear or at the limit, otherwise repeat automatically. No routine human checkpoint. User closure never starts another model turn by itself. Stop applies throughout.

### Durable decisions and races

Store the current draft, round, phase, step counts, failures and comment threads by run. Guard updates by running status, round, phase and turn identity because phases repeat. Store decisions separately from reply updates to prevent stale model responses from overwriting user actions. Expose validated state through the existing session snapshot and polling. Keep raw inference private.

Add a human-only POST under the project board at `/cards/{card_id}/runs/{launch_id}/comments/{comment_id}/close` with no caller-supplied actor or disposition. Check project access, enabled board and run ownership. Use one guarded write from open to accepted risk with user attribution and a board event. Author closure uses the same guard with the scheduled membership and records resolution. First commit wins. Replay a successful user closure without another event. Reject incompatible or late changes with 409 and hide unavailable resources with 404. Refresh the view on conflict. Stop and publication serialize against the same run.

### Result compatibility

Add optional Review data to scenario progress and a `review` object to result detail, with a kind marker in summaries and detail. Treat absent kind as Ideas. Keep all existing required fields, using empty option and unscored arrays for Review and the shared failures list. This avoids weakening the Ideas contract. Render by kind in chat and history. Build final text and thread records from committed state with separate open and accepted ID lists, preserving authors, replies and decision actors. Commit exactly one immutable document with completion. Reuse the project attachment snapshot without including the source transcript.

## Risks / Trade-offs

- Fast automatic rounds can finish before user intervention → expose blockers as soon as validated and explain the effect of Close inline. Keep Stop available without forcing a pause.
- Failed author checks can leave disputes open → disclose failures and retain each unresolved blocker at the limit.
- Legacy clients may mislabel new card types or render empty rankings → deploy tolerant readers first and gate new controls on capability support.

## Migration Plan

Rebuild affected SQLite card and run tables with widened type and phase checks in a versioned migration. Preserve creation types, replay data, history, foreign keys, indexes and existing documents. Add Review state without backfilling old runs. Verify upgrade with deleted source chats and disabled boards. Roll out schema and readers before advertising Review. For rollback disable new launches, interrupt unfinished reviews and keep compatible readers. Restore a pre-upgrade backup before reverting to an incompatible binary.
