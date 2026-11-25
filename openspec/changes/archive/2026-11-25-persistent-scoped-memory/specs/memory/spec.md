# Spec Delta

## ADDED Requirements

### Requirement: Memory exposes an asynchronous backend-independent contract

Internal callers SHALL use asynchronous add, get, search, update, delete, and list operations. IDs and list cursors SHALL be opaque. Entries SHALL contain plain text, creation and update timestamps, optional source agent and session IDs, a scope, and free-form JSON object metadata. Source IDs SHALL remain independent of scope.

#### Scenario: An entry is saved and retrieved

- **WHEN** a caller adds an entry with text, source IDs, scope, and metadata
- **THEN** the store returns an opaque ID and timestamps and get returns the stored values

#### Scenario: An entry is updated

- **WHEN** a caller updates a live entry's text, scope, or metadata
- **THEN** subsequent reads reflect the changes and retain its ID, creation timestamp, and source IDs
- **AND** the update timestamp records the update

### Requirement: Regular runtimes use durable full-text memory

Regular CLI and server turns SHALL share SQLite memory at `memory.db` in the resolved data directory. The session database SHALL be a separate file. Search SHALL match indexed entry text and interpret input as plain text. Empty, punctuation-only, and no-match searches SHALL return no results.

#### Scenario: An entry survives a restart and is indexed

- **WHEN** an entry is saved, the runtime restarts with the same data directory, and another runtime searches for a term in the entry text
- **THEN** it returns the persisted entry if eligible in the query context
- **AND** updating the text makes the new text searchable and removes matches attributable only to the old text

#### Scenario: A search contains operator punctuation

- **WHEN** a caller searches ordinary input containing quotes, parentheses, or other search-language operators
- **THEN** search interprets it as plain text and does not fail because of query syntax

#### Scenario: A session database override aliases memory

- **WHEN** a regular runtime is configured to use the memory file as the session database
- **THEN** startup fails before either database is opened

### Requirement: Memory deletion retains the stored record

Delete SHALL set a deletion timestamp and retain the record. Get, search, and list SHALL omit deleted entries by default and SHALL support explicitly including them. Deleting an already deleted entry SHALL preserve its deletion timestamp. Updating an unknown or deleted entry and deleting an unknown ID SHALL produce the memory not-found outcome.

#### Scenario: Soft deletion survives reopening

- **WHEN** an entry is deleted and the store is reopened
- **THEN** normal get behaves as for an unknown ID and normal search and list omit the entry
- **AND** with deleted entries explicitly included the entry and deletion timestamp are available to eligible reads

### Requirement: Memory list has stable ordering and opaque pagination

List SHALL apply the same context eligibility, all-memory ranking groups, and deletion rules as search, without a text query. Within each group, or across eligible entries in relevant mode, list SHALL use descending update time and a stable ID tie-break. List SHALL support opaque continuation cursors. Get SHALL apply the same eligibility and deletion rules to its requested ID.

#### Scenario: A narrow list limit follows scope filtering

- **WHEN** a caller pages through a mixture of eligible and out-of-context entries in relevant mode against an unchanged store
- **THEN** the pages contain only eligible entries in order with no duplicates or omissions

#### Scenario: An all-memory list spans ranking groups

- **WHEN** an all-memory list is paged with both context-bound and unrelated entries
- **THEN** project matches come first, followed by matching workspace, agent, or user entries
- **AND** system and unrelated entries follow in the final group

### Requirement: Projectless recall uses the requested context mode

The absence of a project ID SHALL omit the project match. Other dimensions SHALL continue to apply using the requested mode, which defaults to relevant.

#### Scenario: A projectless session recalls memory

- **WHEN** a projectless session in workspace A searches in relevant mode
- **THEN** system entries, workspace A entries, and matching agent or user entries are eligible
- **AND** project entries and entries bound only to other workspaces, agents, or users are ineligible

### Requirement: Legacy memory becomes system memory

An upgrade that encounters entries in a recognized legacy memory format SHALL migrate them to system scope, preserving their content and existing data. Migration SHALL be atomic and safe to retry. An installation with no legacy entries SHALL start with an empty store.

#### Scenario: An upgrade encounters a legacy entry

- **WHEN** a recognized legacy source contains an entry, including one with a historical project label
- **THEN** the migrated entry is eligible as system memory and the prior label is retained as historical metadata when present
- **AND** retrying the upgrade does not duplicate the entry

#### Scenario: An installation used the shipped stub

- **WHEN** the persistent store is initialized on an installation with only the shipped stub memory
- **THEN** the store starts empty

## MODIFIED Requirements

### Requirement: Memory entries carry the creating session's project

Each entry SHALL have one scope value in metadata, selected from system, workspace, project, agent, and user. A non-system scope SHALL carry its binding ID. The session-originated write helper SHALL derive provenance and default a project session's entry to its stored project. Without a project it SHALL default to system scope.

#### Scenario: A project session creates an entry

- **WHEN** an internal memory writer creates an entry for a session associated with a project
- **THEN** the default scope carries that session's project ID, including when the project has no usable directory

#### Scenario: A projectless write or legacy entry

- **WHEN** a projectless session creates a default-scoped entry or an upgrade encounters an existing entry without a project label
- **THEN** it is available at system scope and its content is preserved

### Requirement: Project scope includes the session's project and global matches

Relevant mode SHALL include system entries and matching workspace, project, agent, or user entries. Workspace and project eligibility SHALL follow the context's workspace and project IDs. Agent and user bindings SHALL match independently of each other and of the workspace and project. An absent ID SHALL match no binding of its kind. Relevant search SHALL preserve full-text match order among eligible entries, then apply the limit.

#### Scenario: Eligible matches fill the requested limit

- **WHEN** relevant search finds matches bound to the context project, its workspace, the current agent or user, the system, and an unrelated project
- **THEN** the unrelated project is excluded before applying the result limit

#### Scenario: An agent or user matches independently

- **WHEN** a matching agent entry or matching user entry was created in a different project or workspace
- **THEN** it is eligible through its own binding

### Requirement: All-memory scope prioritizes the session's project

All-memory mode SHALL consider matches across the store. Search SHALL rank the context's project matches first, then matches explicitly bound to the context's workspace, agent, or user, then the remaining matches, including system entries. Search SHALL preserve full-text match order within each group, use a stable tie-break, and apply the limit after ranking.

#### Scenario: Project matches outrank other matches

- **WHEN** an all-memory search finds a weaker current-project match and stronger current-workspace, system, and other-project matches
- **THEN** the current-project match comes first, followed by the current-workspace match
- **AND** the system and other-project matches retain their relative full-text order and can fill remaining slots

## REMOVED Requirements

### Requirement: Projectless recall uses all memory without project priority

**Reason**

A projectless session can still have workspace, agent, and user bindings and should use the same default relevance mode.

**Migration**

Callers that need the former broad candidate set can explicitly request all-memory mode.
