## ADDED Requirements

### Requirement: Card-owned result records

Stores supporting board results SHALL use one immutable record model for Ideas, Review and Debate. Each result SHALL have a stable result ID, owning project and card, creation time and kind. The model SHALL distinguish optional author, textual summary and structured document from optional launch provenance. A scenario publication SHALL require a document and its original launch and session references.

#### Scenario: Distinct scenarios on one card

- **WHEN** different launches on a card publish Ideas, Review and Debate results and the card is subsequently edited
- **THEN** each result retains its own identity, time, original kind, provenance and complete document
- **AND** the current card type and taker never replace historical kind or authorship

#### Scenario: Scope and lifecycle

- **WHEN** the originating chat moves to another project or is deleted
- **THEN** its published document remains available to authorized readers in the original project and the original run still references it
- **AND** disabling the board suspends access, re-enabling restores it and deleting its project removes its results

### Requirement: Atomic scenario result publication

A successful publication SHALL commit exactly one result for the project, card and launch together with the existing scenario completion effects. Late, duplicate, failed or cancelled publication SHALL leave no additional result, completion or board event. Readers SHALL never observe a partially published result.

#### Scenario: Stop competes with publication

- **WHEN** cancellation and final publication race
- **THEN** either the completed scenario exposes its single immutable document or cancellation wins and exposes none
- **AND** a late publisher cannot overwrite a committed document or revive an interrupted run

#### Scenario: Failure after result insertion

- **WHEN** the store fails before committing the associated scenario state
- **THEN** no inserted result, completion status or event from that transaction survives
- **AND** reopening preserves the existing scenario interruption and recovery rules

### Requirement: Lossless board result upgrades

Upgrading a populated store SHALL retain every result and its established project, canonical card, launch and historical session references. Existing document contents, result IDs, timestamps, list ordering, optional field presence and captured input snapshots SHALL survive. Storage SHALL treat a missing legacy kind as Ideas internally without inventing an author, summary or new public field.

#### Scenario: Legacy and current documents coexist

- **WHEN** an upgraded store contains an untagged Ideas document and tagged Review and Debate documents
- **THEN** listing and fetching them produce the same data and field presence as before upgrade, including ordering by descending creation time and descending result ID on ties
- **AND** reopening makes no further changes

#### Scenario: Historical card identifier

- **WHEN** an earlier upgrade remapped a colliding card ID while retaining the original ID inside an immutable document
- **THEN** access and run lookup follow the canonical owner and the stored document remains unchanged

#### Scenario: Reuse across tasks

- **WHEN** a saved result is selected as input to a later launch on another card in the same enabled project
- **THEN** the launch receives the same separate snapshot as before and previously captured inputs remain unchanged
- **AND** missing, incomplete, disabled or foreign results cannot be attached
