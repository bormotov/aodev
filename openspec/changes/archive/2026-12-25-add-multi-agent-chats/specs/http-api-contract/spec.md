# Spec Delta

## MODIFIED Requirements

### Requirement: Session creation modes are exclusive

`createSession` SHALL accept optional `title` with one of `agent_id`, inline `backend_id` or, with `multi-agent-chats`, `agent_participants`. Inline `system_prompt` defaults to empty and `max_steps` to 100. Optional inline `model` follows model binding rules, using the configured binding when known for null or omission. OpenAPI SHALL deprecate all inline configuration fields. Sessions SHALL store each resolved agent reference and any session role IDs without per-session configuration overrides.

#### Scenario: Reject mixed input

- **WHEN** a client sends `agent_id` alongside any inline configuration field
- **THEN** the API returns `400 validation_error` and creates no session

#### Scenario: Select an unknown or archived agent

- **WHEN** a client selects an unknown agent or an archived agent
- **THEN** the API returns `404 agent_not_found` or `409 agent_archived`, respectively, and creates no session

#### Scenario: Inline defaults

- **WHEN** a client creates a session through inline configuration and omits `max_steps`
- **THEN** the resolved persisted agent has a maximum step count of 100

#### Scenario: Inline session uses resolved agent

- **WHEN** a client creates a session through the inline compatibility path
- **THEN** the API resolves a persisted agent before creating the session
- **AND** subsequent session responses expose that agent's current configuration

### Requirement: Session membership representation
Every full Session response SHALL include `session_participants` with one user and one to four ordered agents carrying opaque `id` and `kind` (`user` or `agent`). Only agents SHALL include `agent_id` and, with `session-roles`, individual `session_role_ids`. Group agents SHALL include `display_name`. Top-level agent and role fields SHALL describe the first agent. Author-derived `participants` and viewer semantics SHALL remain unchanged.

#### Scenario: Empty session and later tool use
- **WHEN** a client creates an empty single-agent chat, runs a tool and lists, retrieves or renames the session
- **THEN** the new list always contains the same pair while the legacy list starts with the configured agent and grows to include all persisted authors

#### Scenario: Strict input
- **WHEN** a client supplies `session_participants` in creation or patch input or `participant_id` in turn input
- **THEN** the server rejects the unknown field with 400 validation_error and makes no change

### Requirement: Errors use RFC 9457 problem+json
Errors SHALL use `application/problem+json` (RFC 9457) with an extra machine-readable `code`. Error codes: `validation_error` (400), `unauthorized` (401), `session_not_found`, `turn_not_found`, `backend_not_found`, `agent_not_found` (404), `session_busy`, `answers_pending`, `session_conflict`, `agent_name_conflict`, `agent_archived` (409), `events_expired` (410), `internal_error` (500).

#### Scenario: Problem document carries a code
- **WHEN** an error response is returned
- **THEN** the body is a Problem+JSON document with a `code` field

### Requirement: Turn lifecycle - explicit cancellation
Client cancellation SHALL be explicit via `cancelTurn` or group Stop all. For `cancelTurn` only the user message and previously committed output remain. Harness-detected repetition SHALL use the interruption outcome.

#### Scenario: Partial assistant text is not stored on cancel
- **WHEN** `cancelTurn` cancels a turn while assistant text is partial
- **THEN** the partial text is not stored, and the user message remains

### Requirement: Turn lifecycle - one active turn per session
At most one turn SHALL be active per session. Except during group answer processing, `createTurn` on a busy session SHALL fail with `409 session_busy`, carrying the id of the active turn. A write that conflicts with a concurrent session change SHALL fail with `409 session_conflict`.

#### Scenario: createTurn on busy session fails
- **WHEN** `createTurn` is invoked for a single-agent session with an active turn
- **THEN** the response is `409 session_busy` and carries the active turn id

## ADDED Requirements

### Requirement: Group creation input
Servers offering group chats SHALL advertise `multi-agent-chats` with `agents` and `session-roles`. The new `agent_participants` array SHALL accept one to four strict objects with required `agent_id`, `display_name` and optional `session_role_ids` under existing eligibility and role validation rules. It MUST exclude top-level agent, inline configuration and role selection fields.

#### Scenario: Invalid group
- **WHEN** a request mixes modes, supplies invalid names, count or unknown fields
- **THEN** it fails with 400 validation_error without creating a session

#### Scenario: Invalid last member
- **WHEN** the final participant references an archived role
- **THEN** creation fails with 409 role_archived and no membership is saved

### Requirement: Address ordinary input
Both createTurn and submitSessionInput SHALL accept optional `recipient_ids` for ordinary messages, including typed parts. Values MUST form a nonempty array of distinct local agent participant IDs. Invalid selections SHALL return 400 validation_error before admission. Success SHALL return 202 and Location for the first running Turn. Each selected Turn SHALL expose its participant_id and shared user_message_id.

#### Scenario: Order independent of selection
- **WHEN** the caller submits B then A in a chat ordered A then B
- **THEN** the response identifies A and the later turn for B references the same stored message

#### Scenario: Reject bad selection
- **WHEN** the field is null, empty, repeated in its entries or includes a user or unknown membership
- **THEN** no input, selection or turn is committed

### Requirement: Read and stop selected work
Full group Session responses SHALL expose `recipient_ids` for the next default and `pending_turns` in execution order, each with participant_id and user_message_id. The active turn SHALL remain separate. POST /v1/sessions/{session_id}/messages/{message_id}/cancel SHALL stop all work for that input idempotently and return 200 with the Session. Existing cancelTurn SHALL target only its named turn.

#### Scenario: Stale stop
- **WHEN** cancellation is retried for a completed message after a later message starts
- **THEN** the later turn and queue remain unchanged

#### Scenario: Observe advancement
- **WHEN** A terminates with B and C previously pending
- **THEN** the session identifies B's active turn and only C remains pending

### Requirement: Group messages while answers are pending
In chats with multiple agent participants, createTurn and submitSessionInput SHALL reject new user messages with HTTP 409 and problem code `answers_pending` until the last answer ends, including during waits and handoffs. The rejection MUST leave history, recipients and execution unchanged. The rule SHALL depend on membership count regardless of recipient count.

#### Scenario: Only one recipient
- **WHEN** A alone is selected in a group and the user submits another message during A's approval wait
- **THEN** the API returns 409 answers_pending and still accepts approval answers and cancellation

### Requirement: Stop all outcomes
Group Stop all SHALL preserve any partial visible assistant answer marked `cancelled` in history and close pending approvals. Every waiting turn SHALL become `cancelled` without starting. Clients SHALL be able to read each cancellation by message and participant after reload, separately from pending work.

#### Scenario: Inspect after stopping
- **WHEN** A has finished, B has streamed text and C is waiting when Stop all succeeds
- **THEN** A's answer is unchanged, B's partial answer is marked cancelled, C has a cancelled outcome without output and no work remains pending
