# Spec Delta

## MODIFIED Requirements

### Requirement: Regular runtimes use durable full-text memory

Regular CLI and server turns SHALL share SQLite memory at the effective `memory.path` startup setting, defaulting to `memory.db` in the resolved data directory. The session database SHALL be a separate file. Search SHALL match indexed entry text and interpret input as plain text. Empty, punctuation-only, and no-match searches SHALL return no results.

#### Scenario: An entry survives a restart and is indexed

- **WHEN** an entry is saved, the runtime restarts with the same data directory, and another runtime searches for a term in the entry text
- **THEN** it returns the persisted entry if eligible in the query context
- **AND** updating the text makes the new text searchable and removes matches attributable only to the old text

#### Scenario: A search contains operator punctuation

- **WHEN** a caller searches ordinary input containing quotes, parentheses, or other search-language operators
- **THEN** search interprets it as plain text and does not fail because of query syntax

#### Scenario: A session database override aliases memory

- **WHEN** a regular runtime is configured to use the same underlying file for session and memory storage, including through symlinks or hard links
- **THEN** startup fails before either database is opened

#### Scenario: A new memory database location is selected

- **WHEN** a regular runtime starts with a different effective memory path
- **THEN** it uses the database at that location, initializing an empty store if the file is absent
- **AND** any previously used memory database remains intact at its original location

## ADDED Requirements

### Requirement: Memory HTTP list and search support exact scope binding filters

Servers advertising `memory-scope-filter` SHALL also advertise `memory`. List and search SHALL accept paired `scope_kind` and `scope_id` parameters with `mode=all` and no context selectors. The pair SHALL select only entries whose stored scope kind and binding ID both match. Supported kinds SHALL be workspace, project, agent, and user. Omission of both parameters SHALL preserve existing query behavior.

#### Scenario: Match a stored scope binding

- **WHEN** a client filters for a project scope with a particular opaque ID
- **THEN** eligible entries with that project binding are included even if their provenance refers to another agent or session
- **AND** system entries, other projects, and other scope kinds with the same ID are excluded

#### Scenario: Filter before applying limits

- **WHEN** matching entries are interleaved with newer or higher-ranked out-of-scope entries and the client requests a limited list or search with the exact filter
- **THEN** the existing deletion visibility rule and exact filter apply before pagination or the search limit
- **AND** pagination with the same filter and deletion setting covers the eligible list in stable order while the store is unchanged

#### Scenario: Reject invalid filter combinations

- **WHEN** a client supplies an incomplete pair, an unsupported kind, a malformed ID, or the pair with contextual selectors or without `mode=all`
- **THEN** the API returns `400 validation_error`
