## MODIFIED Requirements

### Requirement: Atomic task association

The originating operation, association, provenance and eligible first title SHALL commit together. Take into chat SHALL include the accepted user message, turn admission and any required workflow transition in this boundary. Duplicate retries SHALL reproduce the original acceptance without another action. The same rules SHALL apply in memory and after SQLite reopen.

#### Scenario: Admission failure

- **WHEN** turn admission rejects a busy chat, project mismatch or invalid recipients, or persistence fails before commit
- **THEN** no partial title, link, event, message, turn or card change remains

#### Scenario: Concurrent take

- **WHEN** another actor takes the card first
- **THEN** the second operation cannot replace the first taker and an accepted submission on a task-result-history board registers its own worker while retaining In progress
- **AND** a successful workflow transition invalidates stale pending edit proposals through normal card revision handling

### Requirement: Atomic scenario result publication

A successful publication SHALL commit exactly one result for the project, card and launch together with the existing scenario completion effects. Late, duplicate, failed or cancelled publication SHALL leave no extra document, completion or duplicate board event. A committed failure or cancellation on a history-enabled board SHALL record one textual outcome separately from document publication. Readers SHALL never observe a partially published result.

#### Scenario: Stop competes with publication

- **WHEN** cancellation and final publication race
- **THEN** either the completed scenario exposes its single immutable document or cancellation wins and exposes none
- **AND** a late publisher cannot overwrite a committed document or revive an interrupted run

#### Scenario: Failure after result insertion

- **WHEN** the store fails before committing the associated scenario state
- **THEN** no inserted result, completion status or event from that transaction survives
- **AND** reopening preserves the existing scenario interruption and recovery rules

## ADDED Requirements

### Requirement: Atomic active worker lifecycle

Each accepted start SHALL atomically add a worker, capture prior context, update the card and persist applicable launch, turn, association and replay data. Each terminal write SHALL atomically append its result, remove only the targeted worker, evaluate the remaining list and update the card. Each operation SHALL advance the card revision, invalidate stale edit reviews and emit one board.updated event. Rejections and replays SHALL emit none.

#### Scenario: Two finishes race

- **WHEN** distinct workers finish concurrently
- **THEN** both results survive in stable commit order and the final column follows the last committed outcome and remaining workers
- **AND** an interrupted transaction leaves no partial summary, removed worker, revision or event

#### Scenario: Duplicate finish and restart

- **WHEN** two callers target one worker and the accepted request is retried after reopen
- **THEN** only one result is stored, the matching retry returns its original receipt and the other caller receives a conflict
- **AND** workers added since the first finish remain active

### Requirement: Preserve prior results and work context

An upgrade SHALL preserve existing document identities, timestamps, ownership, availability, snapshots, session links and historical takers. It SHALL NOT invent summaries or reconstruct workers from historical taker or chat links alone. Outstanding work SHALL survive reload. Reopening a task SHALL retain its complete result history.

#### Scenario: Previously taken work

- **WHEN** an old In progress card has no provable active work
- **THEN** it remains In progress with an empty worker list and may be taken again
- **AND** cards with existing Done or Backlog state retain their columns unless live work is established

#### Scenario: Mixed result types

- **WHEN** a card has old scenario documents, successful summaries and failed or cancelled results
- **THEN** all remain ordered and independently readable after a restart, even after the originating session is moved or deleted
- **AND** only eligible published documents appear in existing document pickers and launch result references
