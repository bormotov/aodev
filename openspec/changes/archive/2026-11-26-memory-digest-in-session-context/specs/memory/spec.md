# Spec Delta

## ADDED Requirements

### Requirement: The digest selects active contextual memory by recency

The digest SHALL include only active entries eligible in relevant mode. It SHALL rank eligible entries by descending update time with ascending opaque entry ID as a stable tie-break. Selection SHALL be independent of the user's message text and read-only.

#### Scenario: Mixed scopes and deleted entries

- **WHEN** stored memory includes system entries, entries bound to the session's workspace, project, agent, or user, entries bound to unrelated IDs, and soft-deleted entries
- **THEN** only active system entries and active matching entries are eligible
- **AND** agent and user bindings can match independently of workspace and project
- **AND** an absent context ID matches no binding of its kind

#### Scenario: Updated entries and tied timestamps

- **WHEN** an update makes an entry newer than another entry and multiple entries share an update time
- **THEN** the updated entry ranks by its new update time and the tied entries appear in ascending ID order
- **AND** all eligible scopes use the same recency order

### Requirement: The digest fits whole escaped entries within its budget

The digest SHALL use the shared model-facing memory presentation rules. It SHALL include the longest contiguous prefix of ranked entries whose complete rendered block fits the configured UTF-8 byte budget. The limit SHALL include the trusted instruction, delimiters, serialization, and escaping. An empty prefix SHALL produce no block.

#### Scenario: Escaping and delimiters count toward the budget

- **WHEN** eligible entries contain non-ASCII text or strings resembling memory delimiters and model control markers
- **THEN** the shared renderer encodes them as data and preserves scope and available provenance
- **AND** the complete rendered block is within the budget, with an exact fit allowed

#### Scenario: The next entry would exceed the limit

- **WHEN** adding the next ranked entry would exceed the budget
- **THEN** the digest ends at the last entry that fits
- **AND** it omits the section if even the first entry cannot fit
