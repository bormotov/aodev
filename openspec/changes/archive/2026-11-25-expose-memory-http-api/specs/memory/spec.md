# Memory HTTP API

## ADDED Requirements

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
