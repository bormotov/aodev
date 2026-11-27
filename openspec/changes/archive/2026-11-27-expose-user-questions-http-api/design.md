# Design

## Context

The existing `ask_user` implementation suspends a turn at a durable tool-call boundary. `TurnRunner` restores pending checkpoints and schedules ready continuations on startup. Its pending lookup can currently return a ready checkpoint, its submission path collapses distinct rejection cases into one result, and it binds checkpoints to the implicit local human. The HTTP layer does not expose the checkpoint, and its normal cancellation path only cancels the current task. The event log is process-local. See [proposal.md](proposal.md) for motivation.

## Goals / Non-Goals

**Goals**

- Make a durable wait discoverable and actionable through the authenticated v1 session resource.
- Resume the same turn once after a committed answer or dismissal, preserving its original execution context and remaining budget.
- Make reconnect behavior usable with the existing turn SSE stream and session reads.

**Non-Goals**

- Durable replay of the full SSE log or recovery of arbitrary in-flight model or tool work.
- New transport, UI, or permission workflows.

## Decisions

### Extend the existing session and turn resources

Use the `user-input` capability and the session-scoped routes in the contract delta. Return an `items` envelope with zero or one visible item because the runner reserves one active turn and one pending checkpoint per session. Add `waiting_for_user` to the shared Session representation. Keep the existing Turn status enum and active turn ID so clients that predate the capability continue to recognize the turn as active. Derive both session fields from a consistent active-turn view to avoid combining an old turn ID with a later wait.

Use `UserInputRequest` for the public request shape, with `id`, `turn_id` and `questions`. Both events carry that object as `request` with a top-level `turn_id`. The resolution event also carries `outcome`. Both mutation responses carry `request_id`, `turn_id` and `outcome` as an acceptance receipt. The server uses the viewer identity from the initiating user message and the same identity path on subsequent interactions. Storage checkpoints, assistant call IDs and actor bindings stay internal to the input resource. Turn SSE authorization must check that the turn belongs to the path session and that user-input data is visible to the viewer. The single-host viewer identity continues to be stable across token rotation.

### Use guarded resolution and a compact receipt

Use the existing strict request reader and generated DTOs for wire validation, then validate the complete answer against the stored questions. The route supplies the request ID to the harness. The wire format follows the current harness rule of one answer form per question, with selections and free text allowed across different questions in a single submission. Dismissal commits an explicit machine-readable declined result for the original tool call. It uses the same ready continuation path as an answer. Keep a compact resolution record keyed by session and request, with turn, bound viewer and outcome, atomically with resolution or cancellation. This lets the service distinguish a retry from a miss after the consumable checkpoint has been removed or replaced. The record carries no submitted answer text and follows session deletion.

Make the store transition authoritative for answer, dismissal and cancellation races. Use the same store contract for memory and SQLite implementations. The runner schedules from the committed continuation once and uses the stored user identity, history position and effective turn controls on resume. Wire `cancelTurn` into the durable cancellation path for a parked turn and preserve existing idempotent terminal behavior.

### Publish after commit and recover through session reads

Serialize publication and resolution for the same live turn. Append `user_input.requested` after checkpoint commit and `user_input.resolved` after outcome commit and before dispatching resumed execution. Validate against the latest pending state even when a client submits from replay. Keep the stream open during idle waits with heartbeat comments and apply normal event limits and terminal behavior. If the event limit terminates a parked turn, invalidate its pending input as part of finalization.

The SSE log stays transient. Reserve and persist the sequence high-water mark for events at the recoverable checkpoint and resolution boundaries before making those events available. Restored logs continue above that mark and identify the discarded replay range. Validate a supplied cursor before opening the SSE response and return `410 events_expired` when the requested history has been lost. A fresh stream can follow subsequent events, with session and pending reads supplying the current wait. A client can first open a fresh stream, read the pending snapshot and reconcile by request ID to cover transitions during reconnect.

### Exercise the feature across the HTTP boundary

Add a deterministic `/ask-user` conformance prompt that drives the same suspend and resolution paths as regular HTTP turns. Gate capability advertisement on an enabled, usable HTTP input path, including durable checkpoint support for regular deployments. Use an isolated test store for the conformance profile and exercise actual process restart with SQLite in server integration tests.

## Risks / Trade-offs

- A client can receive an event after another client has resolved the request. The pending read provides current state and a stale mutation receives a stable conflict.
- A crash between a durable transition and SSE publication can lose the notification. Pending discovery, transcript reads and the persisted resolution identity cover recovery.
- A process may stop after committing a response and before scheduling the continuation. Startup claims ready continuations using the same guarded transition as live execution.

## Migration Plan

Add the ordered SQLite migration for resolution identity and recoverable sequence metadata. Preserve existing pending and ready checkpoints and their IDs. Existing ready checkpoints can seed resolution identity from their stored outcome. Resolutions whose checkpoints were consumed before upgrade have no public request history. Document the migration and its verified pre-upgrade backup in repository guidance. A rollback restores that backup with matching code and discards later writes.
