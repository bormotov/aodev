## ADDED Requirements

### Requirement: Exercise agent board proposals over HTTP

The HTTP-only suite SHALL gate edit cases on project-board-edit-approval and exercise deterministic tool calls through public session turns. It SHALL validate pending requests, stream events, answers, persisted review pages, board reads and Problem responses. Existing tool-approval checks SHALL continue independently.

#### Scenario: Typed creation and edit

- **WHEN** a fixture creates a typed card and proposes a title and description update
- **THEN** the suite checks the effective type, unchanged board before acceptance, preview contents after reconnect and one edit after matching acceptance
- **AND** it checks replay, preserved creation retry, complete history and one board event where supported

#### Scenario: No authorization

- **WHEN** the suite exercises invalid edits, denial, chat assent, unavailable or wrong preview IDs, reusable decisions and cancellation
- **THEN** it verifies no unauthorized mutation, no reusable grant, correct pending or terminal state and a fresh prompt on a new valid call

#### Scenario: Race across sessions

- **WHEN** two sessions review the same revision and attempt to approve different fields
- **THEN** exactly one acceptance succeeds and the loser receives conflict, remains visible as stale and cannot change the winner's values
- **AND** a separate case checks that a direct card mutation also invalidates an outstanding review
