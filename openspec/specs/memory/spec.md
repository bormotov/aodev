# memory Specification

## Purpose

Defines how sessions label entries in shared memory and how those labels influence recall.

## Requirements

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

### Requirement: Memory HTTP operations are optional and protected

The API SHALL advertise `memory` in `GET /v1/info` when it provides entry management, contextual queries, and statistics. All Memory HTTP operations SHALL follow the existing bearer rules and use the shared problem format. Workspace, project, agent, and user IDs in a query select matches within the caller's permitted store.

#### Scenario: Discovery and authentication

- **WHEN** a supporting server has authentication enabled
- **THEN** discovery advertises `memory` and calls without valid credentials receive `401 unauthorized` with a bearer challenge

#### Scenario: Capability unavailable

- **WHEN** the deployment has no manageable memory store
- **THEN** discovery omits the capability and the Memory routes are unavailable

### Requirement: Clients can create and update memory entries

The API SHALL return a new entry with `201` and return the updated entry with `200`. Entries SHALL expose an opaque ID, text, typed scope, source agent and session IDs when known, JSON object metadata, and creation, update, and nullable deletion timestamps. PATCH SHALL replace the supplied text, scope, or metadata fields and preserve the ID, provenance, and creation time.

#### Scenario: Create with defaults

- **WHEN** a client creates an entry with only text
- **THEN** the entry has system scope, empty metadata, no source agent or session, and no deletion timestamp

#### Scenario: Create a scoped entry

- **WHEN** a client supplies a valid scope and metadata
- **THEN** the representation carries that scope and binding and the supplied metadata
- **AND** the direct HTTP write has no session or agent provenance

#### Scenario: Replace metadata

- **WHEN** a client patches an existing live entry with a scope and a metadata object
- **THEN** the entire metadata object and scope are replaced and the update timestamp records the write
- **AND** the omitted text, ID, source and creation time retain their values

### Requirement: Memory HTTP deletion retains the entry

DELETE SHALL soft-delete an entry by opaque ID and return `204` with an empty body, including for an already deleted entry. Repeated DELETE SHALL preserve its original deletion time. By default, get, list, and search SHALL hide deleted entries. `include_deleted=true` SHALL include eligible deleted entries alongside live ones.

#### Scenario: Deleting twice

- **WHEN** a client deletes the same entry twice and requests it with the matching context and `include_deleted=true`
- **THEN** both deletes succeed and the entry retains its first deletion timestamp

#### Scenario: Deleted entries in queries

- **WHEN** a matching entry is deleted
- **THEN** default get returns `404 memory_not_found` and list and search omit it
- **AND** enabling `include_deleted` exposes it to all three reads when the context is eligible

### Requirement: Memory HTTP reads use the core context rules

Get, list, and search SHALL accept independent optional `workspace_id`, `project_id`, `agent_id`, and `user_id` selectors. The default `mode=relevant` SHALL include system entries and entries matching their own scope selector. Omitted selectors SHALL match no binding of that kind. `mode=all` SHALL query across the permitted store and apply the core priority groups.

#### Scenario: Independent selectors

- **WHEN** a client specifies a workspace and an agent or user
- **THEN** entries with that agent or user binding are eligible regardless of their creation context

#### Scenario: No selectors

- **WHEN** a client uses relevant mode without context IDs
- **THEN** only eligible system entries are returned
- **AND** get by ID returns `404 memory_not_found` if the entry falls outside the selected context

#### Scenario: Widen a query

- **WHEN** a client switches to all mode with context IDs
- **THEN** list and search rank matching project entries first, matching workspace, agent or user entries second, and remaining entries third, including system entries

### Requirement: Memory HTTP lists use opaque pagination

Listing SHALL apply scope and deletion filtering before pagination and return an opaque continuation cursor while results remain. Within each priority group, or across all eligible entries in relevant mode, entries SHALL sort by descending update time and a stable ID tie-break.

#### Scenario: Page across ranked matches

- **WHEN** a client follows successive cursors in an unchanged store with the same context, mode, and deletion flag
- **THEN** the pages cover the eligible entries in order without duplicates or omissions

### Requirement: Memory HTTP search returns bounded full-text results

Search SHALL accept a required plain-text query and return bounded results ordered by full-text relevance and a stable ID tie-break within each applicable priority group. It SHALL apply the result limit after eligibility and ranking.

#### Scenario: Empty or unmatched query

- **WHEN** the query is empty, punctuation-only, or matches no indexed text
- **THEN** search succeeds with an empty result list

#### Scenario: Plain text contains operator punctuation

- **WHEN** the query contains quotes, parentheses, or other search punctuation alongside words
- **THEN** it is treated as plain text and receives no query-language syntax error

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

### Requirement: Memory HTTP errors use shared problem documents

Invalid input SHALL return `400 validation_error`. Unknown IDs, context-ineligible reads, hidden deleted reads, and updates to deleted entries SHALL return `404 memory_not_found`. Input schemas SHALL reject unknown body fields and invalid types. System scope SHALL have no binding ID. Every other scope SHALL have a nonempty binding ID.

#### Scenario: Reject invalid input

- **WHEN** a client sends an invalid scope binding, a non-object metadata value, an unsupported mode, an invalid limit or cursor, or a write to a server-owned field
- **THEN** the API returns a validation problem and stores no change

#### Scenario: Mutate an unavailable entry

- **WHEN** a client updates or deletes an unknown ID or updates a deleted entry
- **THEN** the API returns a memory not-found problem

### Requirement: Memory statistics describe stored entries

The statistics operation SHALL report the total stored entries, the deleted subset, counts for all five scope levels, and counts of project-scoped entries by project ID. Total and breakdown counts SHALL include deleted entries and reflect a consistent snapshot. It SHALL report the latest creation, update, or first deletion timestamp, or null for an empty store.

#### Scenario: Counts include retained entries

- **WHEN** a project entry is soft-deleted
- **THEN** total, project scope, and per-project counts retain the entry and the deleted count increases
- **AND** the first deletion contributes to the latest write time while a repeated delete preserves it

#### Scenario: Empty store

- **WHEN** the store has no entries
- **THEN** the total, deleted, and all five scope counts are zero, the project breakdown is empty, and the last write time is null

### Requirement: Memory statistics expose available storage diagnostics

The statistics operation SHALL report the memory storage location and size in bytes where those values are meaningful and available, with null for each unavailable value. The existing system inventory operation remains the source for the memory implementation type.

#### Scenario: Inspect a file-backed store

- **WHEN** the service can report the location and size of its memory store
- **THEN** statistics identify that store and its size without requiring a node identifier
