# Spec Delta

## MODIFIED Requirements

### Requirement: Serial answers
For ordinary messages a multi-agent chat SHALL stay busy for one message, admitting selected members once in creation order unless stopped or interrupted. An individual turn failure or Stop current SHALL allow the next participant to start. Ideas, Review and Debate SHALL run serial turns by phase with distinct IDs per participation. Busy and deferred delivery rules SHALL span phase and round transitions including Debate pauses. Agent output MUST NOT schedule answers.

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

#### Scenario: Paused Debate
- **WHEN** a Debate round ends awaiting the user and there is no active model turn
- **THEN** ordinary sends still return 409 answers_pending and deferred input waits while Stop and Continue remain available
- **AND** continuing schedules distinct turns under the original initiating message without changing ordinary recipient selection
