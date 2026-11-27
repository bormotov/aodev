# Spec Delta

## ADDED Requirements

### Requirement: Interrupted assistant messages retain their interruption metadata

Both session stores SHALL round-trip the interrupted assistant message's ordered content and structured generation interruption. Existing messages SHALL remain readable with their original metadata.

#### Scenario: Interrupted output survives SQLite reopen
- **WHEN** a session with an interrupted assistant message is read after the SQLite store is closed and reopened
- **THEN** the original message ID, author, partial text and reasoning, interruption kind, triggering part, sample, and any originating turn ID are returned

### Requirement: Repetition finalization stores the HTTP turn and message atomically

For an HTTP turn stopped by repetition, both stores SHALL commit the single interrupted assistant message and the failed turn transition as one guarded operation. The operation SHALL require an active turn in the same session and the expected message position.

#### Scenario: Competing finalization or stale message position
- **WHEN** the turn is already terminal or the expected message position is stale
- **THEN** the operation does not append an interrupted message or overwrite the turn outcome

#### Scenario: A finalization write fails
- **WHEN** interruption finalization cannot complete both writes
- **THEN** neither write is committed

#### Scenario: Successful finalization is observed once
- **WHEN** repetition finalization commits and the same request is retried
- **THEN** the session has exactly one new interrupted assistant message and one failed turn outcome
