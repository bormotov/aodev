## ADDED Requirements

### Requirement: Worker indicators on both boards

With task-result-history, project and compact board cards SHALL expose active workers independently of the historical taker and linked chats. Multiple workers SHALL show a numeric indicator derived from list length. An In progress card with zero workers SHALL display an accessible warning with the hint No active workers. Other columns SHALL omit that warning.

#### Scenario: Inspect parallel work

- **WHEN** a manual worker and a group launch are active
- **THEN** the card shows two active executions and expandable details identify each actor or roster, start time and available session link
- **AND** the group is counted once regardless of its membership count

#### Scenario: Resume stalled work

- **WHEN** a card has no active workers in In progress, even with older successful results
- **THEN** it shows the warning, offers eligible starts and has no actionable Finish
- **AND** starting work clears the warning without clearing history

### Requirement: Complete work in a shared dialog

Both boards SHALL use the same accessible Finish modal. It SHALL show the task, target worker and required multiline Result field. With multiple eligible targets the user SHALL explicitly choose one. The primary Finish action SHALL precede neutral Cancel, on the left in a horizontal layout. Confirmation SHALL stay disabled until a valid target and nonblank text are present.

#### Scenario: Submit or dismiss

- **WHEN** the user confirms a valid summary
- **THEN** duplicate submission is suppressed and the returned history and column are reflected on both boards
- **AND** dismissing before submission writes nothing and returns focus to the opener

#### Scenario: Concurrent finish

- **WHEN** the chosen worker finishes elsewhere while the form is open
- **THEN** the UI preserves the entered text, refreshes the card and explains the conflict without automatically selecting or finishing another worker

### Requirement: Expandable card results

Both boards SHALL offer an expandable Results section with total count and newest-first history. Entries SHALL show outcome, timestamp, available author, readable summary and links to accessible documents and conversations. The section SHALL support keyboard operation, pagination, loading, empty and retry states. Existing linked sessions and run history SHALL remain usable.

#### Scenario: Read mixed history

- **WHEN** a user expands Results after repeated work
- **THEN** completed, failed and cancelled entries are distinguishable without relying on color, and legacy documents open without fabricated summaries
- **AND** the user can inspect prior results before starting more work

#### Scenario: Older server

- **WHEN** task-result-history is absent
- **THEN** no worker, history or stall UI is inferred from old taker metadata, and the existing direct Finish action is preserved
