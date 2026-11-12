# Spec Delta

## ADDED Requirements

### Requirement: The loop can accept a caller-supplied user message
The loop SHALL accept a prepared user `Message`, including its identifier and content, together with a flag stating whether that message is already stored. When the flag is set the loop MUST NOT append the message again, MUST use the supplied identifier in its history and event accounting, and MUST begin from the stored message count. When the flag is unset the loop keeps creating and appending the message itself.

#### Scenario: Already persisted input is not duplicated
- **WHEN** a turn runs with a caller-supplied user message marked as already stored
- **THEN** the session contains exactly one copy of that message
- **AND** the message keeps the supplied identifier

#### Scenario: Loop still persists its own input
- **WHEN** a turn runs without a caller-supplied message
- **THEN** the loop creates the user message and appends it once

#### Scenario: Expected count accounts for the stored message
- **WHEN** the caller persisted the user message before starting the loop
- **THEN** the first assistant append uses the message count that includes it

### Requirement: The domain exposes a turn record and a turn store
The domain SHALL define a `Turn` record with an opaque id, session id, status, optional failure reason, error kind and detail, backend id, input message id, and start and finish timestamps. It SHALL define a turn store interface to create, finish, fetch, find the active turn for a session and mark orphaned running turns as failed. Turn identifiers and the interface MUST remain store-agnostic.

#### Scenario: Turn record carries its outcome
- **WHEN** a turn is fetched after finishing
- **THEN** it carries one terminal status, its timestamps and the input message id

#### Scenario: Active turn lookup
- **WHEN** a session has a running turn
- **THEN** the turn store returns that turn as the session's active turn

#### Scenario: Orphan reconciliation
- **WHEN** the store is asked to mark running turns as orphaned
- **THEN** every running turn becomes failed with the given reason

### Requirement: The aggregated response event carries the stored assistant message
The event reporting a completed backend step SHALL carry the assistant `Message` that was persisted for that step, in addition to the aggregated completion, so a consumer can present the message with its stored identifier without re-reading the session.

#### Scenario: Responded event names the stored message
- **WHEN** a backend step completes and the assistant message is persisted
- **THEN** the response event carries that message with its stored identifier
- **AND** the event still carries the aggregated completion

#### Scenario: Failed append emits no response event
- **WHEN** the assistant message cannot be persisted
- **THEN** no response event is emitted for that step
- **AND** the turn ends with the storage or conflict failure reason

### Requirement: Turn failure reasons cover runner-level outcomes
The shared turn failure vocabulary SHALL include `event_limit_exceeded`, `server_shutdown` and `server_restarted` in addition to the loop's existing reasons, so a turn that fails outside the loop still carries a machine-readable reason.

#### Scenario: Runner-level reason is representable
- **WHEN** a turn is failed because its event volume exceeded the cap, the server shut down or the process restarted
- **THEN** the recorded failure reason is respectively `event_limit_exceeded`, `server_shutdown` or `server_restarted`
