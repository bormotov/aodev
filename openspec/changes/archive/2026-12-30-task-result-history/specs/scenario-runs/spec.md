## MODIFIED Requirements

### Requirement: Review progress and interruption
The HTTP session and chat SHALL show round, limit, phase, settled and total steps, failures, current draft, validated threads and status across reloads. Stop SHALL be available throughout active Review. Stop or server restart before publication SHALL prevent further rounds and publication of a Review document and release the chat. Completed results SHALL remain accessible from history.

#### Scenario: Stop during revision
- **WHEN** the user stops during revision and a late replacement draft arrives
- **THEN** the run remains cancelled, no document is published and ordinary chat is available

### Requirement: Debate state and failure handling
Withdrawn cards SHALL remain withdrawn. Other cards with any outstanding objection SHALL be disputed, otherwise revised after a text change and open otherwise. Failed or malformed submissions SHALL contribute nothing and be disclosed. Missing replies or verdicts SHALL leave objections unresolved. A nonempty scheduled phase with no valid submissions SHALL fail the run without a Debate document.

#### Scenario: Missing one verdict
- **WHEN** one critic times out and another returns a valid verdict
- **THEN** the first critic's objection stays open and the second verdict applies

#### Scenario: All critics fail
- **WHEN** every scheduled critique fails
- **THEN** the run fails without claiming agreement

## ADDED Requirements

### Requirement: Scenario work outcomes

On task-result-history boards, successful Ideas, Review and Debate publication SHALL complete the launch worker automatically with one result containing both a concise textual summary and the existing immutable scenario document. Summaries SHALL reflect the published findings, including unresolved issues or absence of a winner. Intermediate phases, failed individual submissions and human pauses SHALL NOT close a worker.

#### Scenario: One document and one summary

- **WHEN** a scenario publishes successfully after multiple rounds
- **THEN** the same result ID identifies the task history entry and the attachable document
- **AND** no separate finish call or duplicate summary entry is required

#### Scenario: Debate waiting for a decision

- **WHEN** a debate pauses for user input and continues
- **THEN** the same worker and input snapshot survive the pause and no result exists until termination

### Requirement: Non-successful scenario outcomes

A failed or cancelled scenario on a supporting board SHALL record exactly one textual task result with the matching outcome and a safe explanation, remove its worker and leave the card In progress. It SHALL publish no attachable scenario document. Existing interruption and cleanup rules SHALL continue to apply.

#### Scenario: Stop wins publication race

- **WHEN** Stop commits before the terminal publication
- **THEN** the cancelled outcome is the only history entry for that worker and late publication has no effect

#### Scenario: Interrupted scenario

- **WHEN** startup marks a running scenario failed
- **THEN** its worker is removed with a failed summary once, repeated recovery is harmless and no new work is dispatched
