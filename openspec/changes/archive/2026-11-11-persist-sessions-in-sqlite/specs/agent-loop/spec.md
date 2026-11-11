# Spec Delta

## MODIFIED Requirements

### Requirement: Turn failures are reported as events

The loop SHALL report a backend error, a tool error, an unknown session, an exceeded step limit, a
session conflict and a storage error as `TurnFailed` with reasons `backend_error`, `tool_error`,
`session_not_found`, `max_steps_exceeded`, `session_conflict` and `storage_error` respectively. A
`backend_error` caused by a backend error MUST also carry that error's kind. It MUST NOT raise for
these conditions, MUST retain messages already appended to the session, and MUST let task
cancellation propagate.

#### Scenario: Unknown session

- **WHEN** a turn is started for a session id the store does not know
- **THEN** the stream ends with `TurnFailed` reason `session_not_found`

#### Scenario: Backend failure keeps partial history

- **WHEN** the backend raises during a turn after the user message was appended
- **THEN** the stream ends with `TurnFailed` reason `backend_error`
- **AND** the session still contains the appended user message

#### Scenario: Backend failure carries its kind

- **WHEN** the backend fails with an error of kind `timeout`
- **THEN** the stream ends with `TurnFailed` reason `backend_error`
- **AND** its `error_kind` is `timeout`

#### Scenario: Tool failure

- **WHEN** a tool raises while executing a requested call
- **THEN** the stream ends with `TurnFailed` reason `tool_error`

#### Scenario: Cancellation propagates

- **WHEN** the task running a turn is cancelled
- **THEN** cancellation propagates instead of being converted into a failure event
- **AND** the backend stream is cancelled

#### Scenario: Closing the event iterator cancels generation

- **WHEN** the consumer closes the event iterator while the backend is still streaming
- **THEN** the backend stream is cancelled and its connection is released promptly
- **AND** partial assistant text is not appended to the session
- **AND** the user message already appended stays in the session

#### Scenario: Session conflict ends the turn

- **WHEN** two turns append to the same session with a stale expected count
- **THEN** the losing turn's stream ends with `TurnFailed` reason `session_conflict`
- **AND** the messages already appended remain in the session

#### Scenario: Storage error ends the turn

- **WHEN** the session store refuses to open or write the database
- **THEN** the stream ends with `TurnFailed` reason `storage_error`

## ADDED Requirements

### Requirement: The loop passes the stored message count on every append
The loop remembers how many messages the session holds and passes it as the expected count on each
append, so concurrent writers cannot silently interleave messages in one conversation.

#### Scenario: Expected count matches on continue
- **WHEN** a turn continues a session whose message count has not changed since it was loaded
- **THEN** the append uses the stored count and succeeds

#### Scenario: Expected count mismatch ends the turn
- **WHEN** a turn continues a session that another writer has appended to in the meantime
- **THEN** the append raises `SessionConflict` and the turn ends with `TurnFailed` reason
  `session_conflict`
