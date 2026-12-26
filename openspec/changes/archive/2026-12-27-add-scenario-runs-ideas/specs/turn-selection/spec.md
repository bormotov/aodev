# Spec Delta

## MODIFIED Requirements

### Requirement: Serial answers
A group chat with multiple agent participants SHALL remain busy while processing one ordinary message, admitting each selected participant once in creation order unless stopped or interrupted. An individual turn failure or Stop current SHALL allow the next participant to start. Ideas SHALL run serial turns by phase with distinct IDs per participation. Busy and deferred delivery rules SHALL span phase transitions. Agent output MUST NOT schedule answers.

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
