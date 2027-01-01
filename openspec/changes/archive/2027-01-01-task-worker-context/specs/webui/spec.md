# Spec Delta

## MODIFIED Requirements

### Requirement: Worker indicators on both boards

With task-result-history, project and compact board cards SHALL expose active workers independently of the historical taker and linked chats. The primary identity SHALL be the executing roster or individual. Show the initiator separately when distinct. Multiple workers SHALL show a numeric indicator derived from list length. An In progress card with zero workers SHALL display an accessible warning with the hint No active workers. Other columns SHALL omit that warning.

#### Scenario: Inspect parallel work

- **WHEN** a manual worker and a group launch are active
- **THEN** the card shows two active executions and expandable details identify each actor or roster, start time and available session link
- **AND** the group is counted once regardless of its membership count

#### Scenario: Resume stalled work

- **WHEN** a card has no active workers in In progress, even with older successful results
- **THEN** it shows the warning, offers eligible starts and has no actionable Finish
- **AND** starting work clears the warning without clearing history

#### Scenario: Human starts work for an agent

- **WHEN** a user launches a task with Beam as the only agent
- **THEN** both board views identify Beam as the current executor without requiring expansion
- **AND** details distinguish Run and the human initiator from any historical taker without depicting a second active worker

#### Scenario: Manual work and historical taker

- **WHEN** an active manual worker has no roster
- **THEN** the actor identifies the worker and the historical taker is never substituted for a missing current executor
- **AND** an old taker and a newer Run can be distinguished with keyboard and screen reader access

#### Scenario: Choose an execution to finish

- **WHEN** a user opens Finish with overlapping assignments including repeated work by the same displayed agent
- **THEN** targets show the same executor names and origins as the card with start time and sufficient distinguishing details
- **AND** the dialog still requires explicit selection among multiple eligible workers and never offers scenario-controlled workers
