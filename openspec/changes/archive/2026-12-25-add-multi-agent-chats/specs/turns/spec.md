# Spec Delta

## MODIFIED Requirements

### Requirement: Execution links preserve authorship
All messages and events produced by a run and its newly appended input SHALL carry its ID independently of authorship. Later selected turns SHALL reference the same input without duplicating it or replacing its original turn ID. Unrelated activity MUST NOT acquire the active ID.

#### Scenario: Branch answer
- **WHEN** a branch answers an inherited tool call
- **THEN** the local result and subsequent output identify the fresh branch turn and inherited messages retain their original links or lack thereof

#### Scenario: Tool exchange
- **WHEN** a user submits input and the agent invokes a tool
- **THEN** input, calls, results, reply and associated events share one turn ID while preserving distinct producer and participant identities

#### Scenario: One input and two executions
- **WHEN** A answers and B fails on the same question
- **THEN** the user message appears once with A's turn ID, both turns reference its message ID and B's failure identifies only B's turn

## ADDED Requirements

### Requirement: Cancellation before dispatch
A queued turn cancelled by Stop all or restart SHALL retain a cancelled outcome linked to the triggering user message and participant without a start time, execution snapshot or generated output. Stop all SHALL mark the active execution cancelled and retain its partial visible text with that status.

#### Scenario: Cancel before the next answer
- **WHEN** A has streamed part of an answer and B is queued when Stop all wins
- **THEN** A's cancelled turn owns the retained partial answer and B's cancellation has no execution or assistant message
