# Spec Delta

## MODIFIED Requirements

### Requirement: Card identity and workflow

Each card SHALL have a stable opaque ID, nonblank title, optional description and column, starting in Backlog. On task-result-history servers, each admitted human or agent Take, Take into chat or Run SHALL add one worker and enter In progress from any column. With task-relations, every fresh start requires all direct prerequisites in Done. Only the last successful finish moves work to Done. Legacy boards retain Backlog to In progress to Done with the original taker and participant finish rules.

#### Scenario: Shared work

- **WHEN** an agent takes a backlog card and another authorized participant finishes that sole worker with a summary
- **THEN** the card retains its ID, shows its original taker and appears in Done

#### Scenario: Unsupported move

- **WHEN** a participant requests completion directly from Backlog or a return from In progress to Backlog
- **THEN** the request fails and the card retains its previous state

#### Scenario: Retry a card creation

- **WHEN** a caller repeats the same creation request with the same creation identifier in a project
- **THEN** it receives the original card ID, while distinct creations may share a title

#### Scenario: An unfinished prerequisite

- **WHEN** an otherwise valid fresh start targets a card with an unfinished dependency on a task-relations board
- **THEN** admission fails with the blocking cards and preserves all prior work

### Requirement: Context for later work

Each accepted start SHALL capture the current title and description plus prior results in commit order, oldest first, including failures and cancellations. Summaries SHALL carry outcome, time and attribution. With task-relations, starts SHALL also capture direct links without importing linked content. Existing structured reports SHALL remain accessible separately. Legacy reports without a summary SHALL provide an identified reference. Later changes SHALL NOT rewrite this input.

#### Scenario: Work overlaps

- **WHEN** worker B starts before worker A publishes, and C starts after A publishes
- **THEN** only C's initial context includes A's result and B retains its original context
- **AND** explicit document attachments, chat transcripts and current task text remain distinct

#### Scenario: Long prior history

- **WHEN** the entire snapshot cannot fit in the model context
- **THEN** the agent receives a marked chronological suffix and can retrieve older pages from the same fixed snapshot through a scoped board tool
- **AND** the complete result history remains accessible to the user

#### Scenario: Follow references selectively

- **WHEN** the card derives from a result of another card and a new worker starts
- **THEN** the worker receives source card and result references alongside its own normal history, without the source summary, transcript or recursive expansion
- **AND** changing links later leaves the admission snapshot and literal first message unchanged
