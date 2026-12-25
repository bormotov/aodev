# Spec Delta

## MODIFIED Requirements

### Requirement: Waiting for input is durable and visible to the harness

The harness SHALL expose the session's waiting-for-user state and pending request only after persistence. A wait SHALL survive elapsed time and, in single-agent chats, process restart until a valid answer, dismissal or explicit cancellation. The turn SHALL perform no model or tool work while waiting.

#### Scenario: Restart while awaiting an answer

- **WHEN** the harness restarts in a single-agent chat after exposing a pending request
- **THEN** the same request is available for the same active session and turn
- **AND** a valid answer resumes that turn without replaying completed work or duplicating the initial user message

#### Scenario: Cancel a waiting turn

- **WHEN** the waiting turn is explicitly cancelled
- **THEN** the turn releases its place for the next eligible turn, the request can no longer be answered, and the already recorded question stays in history

#### Scenario: Restart during group input
- **WHEN** the server restarts while a group turn awaits input or has an accepted answer awaiting resumption
- **THEN** the turn MUST close, any pending request becomes unanswerable and no continuation runs
- **AND** committed answers remain in history and the user can submit a new message
