# Agent User Input Spec Delta

## MODIFIED Requirements

### Requirement: Waiting for input is durable and visible to the harness

The harness SHALL expose the session's waiting-for-user state and pending request only after persistence. A wait SHALL survive process restart and elapsed time until a valid answer, dismissal or explicit cancellation. The turn SHALL perform no model or tool work while waiting.

#### Scenario: Restart while awaiting an answer

- **WHEN** the harness restarts after exposing a pending request
- **THEN** the same request is available for the same active session and turn
- **AND** a valid answer resumes that turn without replaying completed work or duplicating the initial user message

#### Scenario: Cancel a waiting turn

- **WHEN** the waiting turn is explicitly cancelled
- **THEN** the session is released, the request can no longer be answered, and the already recorded question stays in history

## ADDED Requirements

### Requirement: The intended user can decline a request

The intended user SHALL be able to dismiss the entire pending request. The harness SHALL store an explicit declined outcome as the linked tool result before continuing the original turn with its remaining step budget.

#### Scenario: The user dismisses a request

- **WHEN** the intended user dismisses a pending request
- **THEN** the model receives one tool result indicating the user declined to answer
- **AND** the original turn resumes without a new user message or a new turn
