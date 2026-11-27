# Spec Delta

## ADDED Requirements

### Requirement: Publish repetition interruption after durable finalization

When repetition interrupts an HTTP turn, the server SHALL commit the interrupted assistant message and its failed turn outcome together before publishing the interruption. The event SHALL participate in normal ordered SSE replay during retention. The outcome SHALL release the session for its next turn.

#### Scenario: Live event references committed history
- **WHEN** a subscriber receives `model.interrupted`
- **THEN** the partial message is immediately readable from session history
- **AND** `getTurn` reports the matching terminal failure

#### Scenario: Reconnection after the last progress event
- **WHEN** an SSE client reconnects with the sequence ID of the last model delta during the retention period
- **THEN** the server replays the interruption and terminal failure in sequence

#### Scenario: Cancellation competes with interruption
- **WHEN** an explicit cancel request races with repetition finalization
- **THEN** only the first committed terminal transition takes effect
- **AND** if cancellation wins there is no interrupted partial message or interruption event

## MODIFIED Requirements

### Requirement: Cancellation is explicit and idempotent
`cancelTurn` SHALL request cancellation of a running turn, wait at most the configured period for it to stop, and return the turn as it stands. Cancelling a finished turn MUST change nothing. When explicit cancellation wins, the current uncommitted partial assistant text MUST NOT be stored, and the user message MUST remain.

#### Scenario: Cancel twice
- **WHEN** `cancelTurn` is invoked twice for one turn
- **THEN** both requests return the turn without error

#### Scenario: Partial text is discarded
- **WHEN** a turn is cancelled while assistant text is partial
- **THEN** the partial text is not stored and the user message remains

### Requirement: Event volume is bounded
A turn SHALL fail with reason `event_limit_exceeded` when its streamed events exceed the configured per-turn maximum, rather than silently dropping events. A committed repetition's `model.interrupted` and `turn.failed` SHALL form the terminal notification and SHALL be delivered independently of the progress-event cap.

#### Scenario: Event limit reached
- **WHEN** a turn produces more events than the configured maximum
- **THEN** the turn ends failed with reason `event_limit_exceeded`
