## MODIFIED Requirements

### Requirement: Serial answers
For ordinary messages a group chat with multiple agent participants SHALL remain busy while processing one message, admitting each selected participant once in creation order unless stopped or interrupted. An individual turn failure or Stop current SHALL allow the next participant to start. Ideas and Review SHALL run serial turns by phase with distinct IDs per participation. Busy and deferred delivery rules SHALL span phase and round transitions. Agent output MUST NOT schedule answers.

#### Scenario: Skip and continue
- **WHEN** D, C and A are selected from A through D, A fails and the user cancels C
- **THEN** D runs last, B never runs and D's reply starts no further work

#### Scenario: Competing submission
- **WHEN** a second user message arrives while group answers remain
- **THEN** it is rejected with 409 answers_pending without modifying the transcript or queue

#### Scenario: Phase handoff
- **WHEN** a participant finishes proposing and later scores other options
- **THEN** both turns reference the same input and competing user submissions between phases return 409 answers_pending

#### Scenario: Ordinary follow-up
- **WHEN** the user sends a new message after the scenario ends
- **THEN** ordinary selection applies once per selected membership without another scoring phase

#### Scenario: Repeated Review participation
- **WHEN** a reviewer comments, checks the holder's revision and comments again in a second round
- **THEN** all three turns have distinct IDs and the same initiating input
- **AND** ordinary messages receive 409 answers_pending between rounds while user blocker decisions and Stop remain available
