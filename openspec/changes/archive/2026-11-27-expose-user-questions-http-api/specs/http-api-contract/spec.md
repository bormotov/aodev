# HTTP API Contract Spec Delta

## MODIFIED Requirements

### Requirement: Event types

Event types SHALL include `turn.started`, `memory.recalled`, `model.requested`, `model.delta` (`step`, `part` of `text` or `reasoning`, `text`), `model.responded` (the full assistant message), `tool.called`, `tool.returned`, and terminal events `turn.finished`, `turn.failed`, `turn.cancelled` (each carries the `Turn`). Implementations advertising `user-input` SHALL also support `user_input.requested` and `user_input.resolved`. Event payloads are transient. Messages, turn records and structured input state are durable.

#### Scenario: Terminal events carry the Turn

- **WHEN** `turn.finished`, `turn.failed` or `turn.cancelled` is streamed
- **THEN** it carries the `Turn` resource

## ADDED Requirements

### Requirement: Clients can discover a pending input request

Implementations supporting HTTP structured input SHALL advertise `user-input` in `getInfo` and include `waiting_for_user` in every Session representation. Authenticated `listPendingUserInput` at `GET /v1/sessions/{session_id}/user-input` SHALL return `200` with an `items` array containing the pending request visible to the caller or an empty array. The existing active turn remains reserved while waiting.

#### Scenario: Reload during a wait

- **WHEN** the intended user retrieves or lists sessions during a pending wait
- **THEN** the affected session has `waiting_for_user: true` and the original `active_turn_id`
- **AND** `listPendingUserInput` returns that request independently of stream retention
- **AND** creating another turn or deleting the session returns `409 session_busy`

#### Scenario: No input is pending

- **WHEN** an existing session has no pending request visible to the caller
- **THEN** its waiting indicator is false and the pending list is empty

### Requirement: Structured input has stable identifiers and ordered display data

A request SHALL carry opaque `id` and `turn_id` values and an ordered, nonempty `questions` array. Each question SHALL carry its opaque `id`, nonblank `text`, `mode` of `single` or `multiple`, and an ordered, nonempty `options` array. Options SHALL carry opaque `id`, nonblank `label` and optional `description`. Text SHALL be literal display data. The transport SHALL convey no permission or approval.

#### Scenario: Event and discovery agree

- **WHEN** a client encounters the same request through SSE and the pending operation
- **THEN** request, question and option IDs, order and display data agree

### Requirement: Clients can answer or dismiss a pending request

Authenticated `answerUserInput` and `dismissUserInput` SHALL accept POSTs at `/v1/sessions/{session_id}/user-input/{request_id}/answer` and `/dismiss` under the same resource. Answer accepts a strict JSON object with an `answers` array conforming to the harness answer rules. Dismissal takes no body. Both operations SHALL return `202` after committing the outcome and SHALL resume the original turn asynchronously.

#### Scenario: One submission mixes answer types across questions

- **WHEN** a submission has one entry per question, each with its `question_id` and either valid `option_ids` or nonblank `text`
- **THEN** the server accepts the submission whether it uses one answer type or both across different questions

#### Scenario: Resolve an input request

- **WHEN** the intended user answers or dismisses a pending request
- **THEN** the response identifies the request and turn and the `answered` or `dismissed` outcome
- **AND** the request disappears from the pending list and the session ceases waiting for that request
- **AND** the original turn continues with one result linked to the original tool call

### Requirement: Invalid or stale input uses problem documents

Input operations SHALL use the existing `application/problem+json` format. The server SHALL leave the wait unchanged on validation failure and prevent duplicate results on retries and races.

#### Scenario: Invalid answer

- **WHEN** an answer omits a question, contains a foreign option ID, violates selection cardinality, or combines options and text in one entry
- **THEN** it returns `400 validation_error` and leaves the request pending

#### Scenario: Unknown or resolved request

- **WHEN** a resolution targets an unknown request, a request outside the session, or one unavailable to the caller
- **THEN** it returns `404 user_input_not_found`
- **WHEN** a resolution instead targets a request the caller could act on that has already been answered, dismissed or cancelled
- **THEN** it returns `409 user_input_not_pending`

#### Scenario: Unknown session or unauthenticated request

- **WHEN** an input operation targets an unknown session
- **THEN** it returns `404 session_not_found`
- **WHEN** an input operation lacks valid credentials on a token-protected deployment
- **THEN** it returns the existing `401` problem

### Requirement: Input events follow committed state

The turn SSE stream SHALL publish `user_input.requested` after the pending request is durable and `user_input.resolved` after answer or dismissal commits, before streaming resumed work. Both SHALL include the same request payload as discovery and the original turn ID. A resolution event SHALL identify the outcome while keeping submitted answers in the normal result path.

#### Scenario: Observe a request and its resolution

- **WHEN** an authorized client watches a turn that requests input and the user responds
- **THEN** the stream emits the request followed by its resolution and any ensuing execution events
- **AND** the wait keeps the stream open with normal heartbeats

#### Scenario: Discover a restored wait after replay expires

- **WHEN** a process restart restores a wait whose SSE history is unavailable
- **THEN** a request for unavailable replay returns `410 events_expired`
- **AND** the client can load pending input and open a fresh stream for subsequent events on the original turn
