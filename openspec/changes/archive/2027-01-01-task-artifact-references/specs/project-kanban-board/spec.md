# Spec Delta

## MODIFIED Requirements

### Requirement: Context for later work

Each accepted start SHALL capture the current title and description plus prior results in commit order, oldest first, including failures and cancellations. Summaries SHALL carry outcome, time and attribution. Starts SHALL capture supported task relations and artifact references without linked content. Existing structured reports SHALL remain accessible separately. Legacy reports without a summary SHALL provide an identified reference. Later changes SHALL NOT rewrite this input.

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

#### Scenario: Start with artifact references

- **WHEN** a fresh Take, Take into chat or Run starts a worker with linked inputs and earlier results
- **THEN** the starting context captures the input references and each included prior result's output references separately, with no linked document bodies
- **AND** a later detach or archival leaves this snapshot and the opening message untouched while live inspection reports current targets

### Requirement: Finish through agent tools

On supporting servers project_board_take SHALL return the worker ID and starting context. project_board_inspect SHALL expose active workers and result access. project_board_finish SHALL require card_id, worker_id and nonblank summary. With task-artifact-references it SHALL accept optional output links for that result. The bundled board, take and finish Skills SHALL explain identity selection, use of previous outcomes and concise reporting of work, checks, limitations and remaining follow-up.

#### Scenario: Ordinary conversation

- **WHEN** an agent replies, asks for input or ends a normal turn without calling finish
- **THEN** the worker remains active
- **AND** explicit finish closes only the identified eligible worker, preserving the distinction between its starter and the result author

#### Scenario: Missing or stale target

- **WHEN** an agent omits the summary, names another card's worker or tries to finish a worker already closed by a different operation
- **THEN** the call fails without appending a result or removing any other worker

#### Scenario: Publish outputs on completion

- **WHEN** an eligible agent finishes a worker with a summary and valid OpenSpec references
- **THEN** the links are committed atomically with that result and do not change input attachments or existing terminal transition rules
- **AND** omitting artifacts preserves the existing Finish flow
