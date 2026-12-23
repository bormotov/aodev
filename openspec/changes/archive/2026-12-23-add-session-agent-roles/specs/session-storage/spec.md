# Spec Delta

## MODIFIED Requirements

### Requirement: Inline session creation resolves to a persisted agent

Existing CLI and HTTP creation paths SHALL resolve to a persisted agent and store its reference separately from any session role IDs. They SHALL preserve request validation and title behavior, and SHALL NOT create per-session configuration overrides.

#### Scenario: Inline configuration is persisted as agent configuration

- **WHEN** a caller creates a session through the supported inline compatibility path
- **THEN** the supplied configuration is resolved to a persisted agent before the session is stored
- **AND** the session stores the agent reference and any requested session role IDs without copying configuration

#### Scenario: New session references an active agent

- **WHEN** a caller creates a session from an agent ID
- **THEN** the session references that active agent and later resolves its current configuration

#### Scenario: The implicit agent has been archived

- **WHEN** a caller creates a session inline after the implicit agent is archived
- **THEN** creation uses a persisted active successor with the requested agent settings
- **AND** the archived agent and its existing session references are preserved

## ADDED Requirements

### Requirement: Store immutable session role references
Both session stores SHALL validate active session roles and commit their ordered, distinct IDs atomically with the session and its agent reference. They MUST NOT copy role contents or global membership. Existing sessions SHALL acquire an empty selection under the verified backup and transactional migration policy.

#### Scenario: Reopen a chat
- **WHEN** a session is reopened after a rename and a server restart
- **THEN** it retains the same session role IDs in first occurrence order and resolves current role contents

#### Scenario: Upgrade an existing database
- **WHEN** a database without session roles is upgraded
- **THEN** all prior sessions have empty session role lists and unchanged agent references, metadata and history

#### Scenario: Concurrent archive
- **WHEN** a selected role becomes archived before creation validates and commits under the store's write lock
- **THEN** creation fails without storing a session or partial assignment
