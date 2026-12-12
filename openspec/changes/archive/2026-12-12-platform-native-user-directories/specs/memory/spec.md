# Spec Delta

## MODIFIED Requirements

### Requirement: Regular runtimes use durable full-text memory

Regular CLI and server turns SHALL share SQLite memory at the effective `memory.path` startup setting, defaulting to `memory.db` in the platform's user data directory, or in the explicitly selected data directory when one is active. The session database SHALL be a separate file. Search SHALL match indexed entry text and interpret input as plain text. Empty, punctuation-only, and no-match searches SHALL return no results.

#### Scenario: An entry survives a restart and is indexed

- **WHEN** an entry is saved, the runtime restarts for the same user, and another runtime searches for a term in the entry text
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
