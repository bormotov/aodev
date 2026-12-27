# turn-selection Specification

## Purpose

Let users choose who answers a question and control the resulting sequence of independent turns.

## Requirements

### Requirement: Remember accepted recipients
Each ordinary user message SHALL address a nonempty set of agent membership IDs. With mention routing, recognized agent targets SHALL replace any valid selection for that message alone, leaving the remembered set unchanged. Otherwise explicit recipients SHALL become the default on acceptance and omission SHALL use the remembered set, initially all. Rejection, failure, cancellation and reload MUST NOT alter that default.

#### Scenario: Repeat a subset
- **WHEN** a first message omits recipients in a chat with A, B and C
- **THEN** all three answer
- **WHEN** a later message selects C and A, C fails and the user reloads and sends without specifying recipients
- **THEN** A and C are selected again

#### Scenario: Temporary override
- **WHEN** A is remembered and a user sends "@C @B @C" in mention mode with A selected in a group ordered A, B, C
- **THEN** B then C answer one shared message and the next send without mentions or selection goes to A

#### Scenario: No agent target
- **WHEN** the user sends "@Unknown @user" in mention mode with B selected
- **THEN** only B answers and B becomes the default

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

### Requirement: Wait and stop
An approval or structured input wait SHALL hold the current place until resolved or terminated. Stop all SHALL close its pending approvals, cancel the current execution, retain its partial visible answer marked cancelled and mark all waiting turns for that message cancelled without starting them.

#### Scenario: Approval
- **WHEN** A requests approval before B answers
- **THEN** the request identifies A, B waits and resolving the request continues A under its existing turn ID

#### Scenario: Stop during approval
- **WHEN** the user stops all while A awaits approval
- **THEN** the request closes, late approval cannot execute the call and B never starts

### Requirement: Queue lifetime
Reloading a client SHALL preserve pending work. Server restart SHALL close interrupted group turns and waits, cancel queued turns, preserve completed answers and release the chat for new messages without resuming the queue.

#### Scenario: Reconnect and restart
- **WHEN** the user reloads while B answers after A with C waiting
- **THEN** B is current and C remains pending
- **WHEN** the server restarts before B completes
- **THEN** A's answer remains, B closes, C is cancelled without starting and a new user message is accepted

### Requirement: Deferred system and cross-session input
System and cross-session input SHALL retain existing delivery semantics while group answers are pending. Processing SHALL wait until the queue ends, including when stopped. This input MUST NOT be rejected as a competing user message or change the selected recipients. System-originated deliveries SHALL be durable and idempotent by delivery identity, and SHALL be processed once in receipt order after group reconciliation or queue completion.

#### Scenario: Delivery during an approval wait
- **WHEN** a system notice and a cross-session outcome arrive while A waits for approval and B is queued
- **THEN** both are delivered normally, neither is processed by A or B during this sequence and both are processed after the queue closes
- **AND** a restart before queue completion preserves both deliveries for ordered processing after reconciliation
