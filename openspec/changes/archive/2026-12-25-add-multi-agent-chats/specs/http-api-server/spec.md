# Spec Delta

## MODIFIED Requirements

### Requirement: One active turn per session
At most one turn SHALL be active per session. During group answers new user messages MUST fail with `409 answers_pending`. Otherwise, a second `createTurn` MUST fail with `409 session_busy` carrying the active turn id. The rule SHALL be enforced both in memory and by the session store so that a second process cannot start a second active turn.

#### Scenario: Busy session
- **WHEN** `createTurn` is invoked for a single-agent session with an active turn
- **THEN** the response is `409 session_busy` with the active turn id

#### Scenario: Group handoff
- **WHEN** a new user message arrives while group answers are running, waiting or changing participants
- **THEN** both submission versions reject it with `409 answers_pending` before appending input or starting work
- **AND** approval answers, stop requests and system and cross-session delivery remain available

### Requirement: Cancellation is explicit and idempotent
`cancelTurn` SHALL request cancellation of a running turn, wait at most the configured period for it to stop, and return the turn as it stands. Cancelling a finished turn MUST change nothing. Group Stop all MUST retain partial visible text marked cancelled and close pending approvals. When individual cancellation wins, the current uncommitted partial assistant text MUST NOT be stored, and the user message MUST remain.

#### Scenario: Cancel twice
- **WHEN** `cancelTurn` is invoked twice for one turn
- **THEN** both requests return the turn without error

#### Scenario: Partial text is discarded
- **WHEN** a turn is cancelled via `cancelTurn` while assistant text is partial
- **THEN** the partial text is not stored and the user message remains

#### Scenario: Stop all races with handoff
- **WHEN** message-scoped Stop all wins before dispatch of the next participant
- **THEN** the server records queued cancellations without dispatch, closes current approvals and retains any current partial visible answer once with a cancelled marker
- **AND** late callbacks cannot restart work or alter a later message

### Requirement: Startup and shutdown reconcile running turns

The runner SHALL preserve and restore durable single-agent user-input continuations only. At startup all other interrupted turns SHALL fail with `server_restarted`. Shutdown SHALL refuse new turns, cancel non-preserved running turns within the grace period and record `server_shutdown` failures. The process MUST exit after the configured wait even if a backend has not stopped.

#### Scenario: Orphaned turn is failed

- **WHEN** the server starts and the store holds an interrupted running turn without a durable user-input continuation
- **THEN** that turn is recorded as failed with reason `server_restarted`

#### Scenario: Graceful shutdown

- **WHEN** the server shuts down while a turn runs without a durable user-input continuation
- **THEN** the turn is recorded as failed with reason `server_shutdown`
- **AND** the process exits within the grace period

#### Scenario: A user-input wait survives server shutdown

- **WHEN** the server shuts down with a single-agent durable user-input continuation
- **THEN** shutdown preserves the continuation and exits within the grace period
- **AND** startup restores the wait or schedules the continuation if its answer already committed

#### Scenario: Group restart
- **WHEN** startup finds interrupted group answers
- **THEN** it closes pending requests, cancels all queued turns and releases the group before accepting messages
- **AND** it schedules no group continuation even if an answer committed before shutdown

### Requirement: Execution-specific finalization
Cancellation, error handling and recovery SHALL finalize only the matching active turn and preserve its snapshot. Late callbacks MUST NOT release a newer turn's reservation or publish a second terminal outcome.

#### Scenario: Cancel a previous turn
- **WHEN** a client repeats cancellation for a terminal turn after a new turn starts
- **THEN** the earlier outcome is returned unchanged and the newer turn remains active

#### Scenario: Recover interrupted generation
- **WHEN** startup finds an interrupted running turn without recoverable work
- **THEN** it records failure with server_restarted and a finish time against that ID and clears its reservation

#### Scenario: Recover durable input
- **WHEN** startup in a single-agent chat finds a pending input request or accepted answer awaiting resumption
- **THEN** the original turn retains its reservation and identity through recovery
