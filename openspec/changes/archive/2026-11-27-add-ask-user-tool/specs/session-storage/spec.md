# Spec Delta

## MODIFIED Requirements

### Requirement: Turn records are durable with one active turn per session

The store SHALL persist turn records with id, session id, status, failure fields, backend id, input message id and timestamps. It MUST enforce at most one active turn per session, including across processes, by rejecting a second active turn. A running turn or a turn with a durable user-input continuation reserves the session.

#### Scenario: Second running turn is rejected

- **WHEN** two writers try to create a running turn for one session
- **THEN** one of them is rejected and only one turn stays running

#### Scenario: Turn survives reopen

- **WHEN** a turn record is written, the store is closed and reopened
- **THEN** the turn can still be fetched with its status and outcome

#### Scenario: A pending request reserves its session after reopen

- **WHEN** a writer attempts to start a turn in a reopened session that has an unresolved request
- **THEN** the store rejects the new turn and retains the existing turn as active

### Requirement: Running turns can be reconciled as orphaned

The store SHALL find the active turn for a session and SHALL mark every running turn without a durable user-input continuation as failed with a supplied reason and finish time, so a process restart can close interrupted execution. It SHALL preserve durably suspended turns, including those with an accepted answer still awaiting resumption.

#### Scenario: Mark orphans

- **WHEN** the store is asked to mark orphaned turns
- **THEN** every interrupted running turn without a durable user-input continuation becomes failed with the supplied reason
- **AND** a finished or cancelled turn is unchanged

#### Scenario: Accepted answer survives interruption before resumption

- **WHEN** the store reopens after the answer commits and before execution takes over
- **THEN** the original turn remains eligible to resume using the committed result
- **AND** reading history returns only one result for that request

## ADDED Requirements

### Requirement: User-input transitions are atomic

The store SHALL atomically persist a request and its continuation, and expose it only with the corresponding assistant call in history. Accepting an answer SHALL atomically append its linked tool result and make the continuation ready. Acceptance, resumption claims, and cancellation SHALL use guarded transitions that prevent competing writers from accepting multiple answers or resuming the same continuation twice.

#### Scenario: Competing answers

- **WHEN** two valid submissions compete for the same pending request
- **THEN** only one becomes the accepted answer and only one tool result is recorded

#### Scenario: Cancellation races with an answer

- **WHEN** cancellation and answer submission contend for the pending request
- **THEN** the recorded transitions follow commit order
- **AND** an answer cannot commit after cancellation or revive a terminal turn
