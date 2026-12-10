# Spec Delta

## ADDED Requirements

### Requirement: Memory records identify their origin and audiences

Every memory record SHALL carry an origin of `stored` or `built-in`. Stored records SHALL use an empty audience list. Built-in records SHALL carry one or more audiences, nonempty document and heading values, system scope, and no fabricated creation provenance. Existing stored records SHALL read as origin `stored`.

#### Scenario: A stored record is read

- **WHEN** a client reads an existing stored memory entry
- **THEN** its origin is `stored` and its audience list is empty

#### Scenario: A built-in record is read

- **WHEN** a read returns packaged documentation
- **THEN** its origin is `built-in`, its audiences are nonempty, and it reports its document and heading
- **AND** it uses system scope with no invented session, agent, workspace, project, or user provenance

### Requirement: Built-in documentation is a read-only memory source

Read operations SHALL compose the stored memory source with the packaged documentation source when the client selects it. Writes SHALL target only stored memory. A built-in ID SHALL resolve through read. Updating or deleting a built-in ID SHALL fail with the read-only error and leave the artifact and stored memory unchanged.

#### Scenario: A built-in chunk is read by ID

- **WHEN** a client reads a built-in documentation ID with valid visibility
- **THEN** it receives the stored chunk text and its document, heading, and audiences

#### Scenario: A built-in mutation is rejected

- **WHEN** a client attempts to update or delete a built-in documentation ID
- **THEN** the operation fails with the read-only error
- **AND** neither the artifact nor stored memory changes

#### Scenario: Stored writes are unaffected

- **WHEN** a client adds or updates a stored entry while documentation is available
- **THEN** the write follows the existing stored-memory rules
- **AND** no documentation record is created, changed, or deleted

### Requirement: Memory reads select stored entries by default

Search and list SHALL return only stored entries when neither origin nor audience is supplied. Supplying an audience SHALL select built-in documentation for that audience and SHALL imply origin `built-in`. An explicit origin of `built-in` SHALL select documentation. Stored and built-in records SHALL NOT be merged in one response.

#### Scenario: Default reads return stored memory

- **WHEN** a client searches or lists memory without origin or audience
- **THEN** the response contains only stored entries

#### Scenario: An audience selects documentation

- **WHEN** a client supplies `audience=user`, `audience=developer`, or `audience=all`
- **THEN** the response contains only built-in documentation chunks matching that audience

#### Scenario: Built-in origin selects all documentation

- **WHEN** a client supplies `origin=built-in` without an audience
- **THEN** the response contains built-in chunks from every audience

### Requirement: Agent memory search can query built-in documentation

`memory_search` SHALL accept an optional audience of `user`, `developer`, or `all`. Omitting it SHALL search stored memory. Supplying it SHALL search only built-in documentation of that audience. `memory_read` SHALL resolve stored and built-in IDs. Built-in tool results SHALL include origin, audiences, document, heading, and the shared escaped presentation.

#### Scenario: Default tool search uses stored memory

- **WHEN** an agent calls `memory_search` without an audience
- **THEN** only stored memory is searched

#### Scenario: Tool search reads user or developer documentation

- **WHEN** an agent supplies an audience
- **THEN** only built-in chunks matching that audience are returned
- **AND** each result identifies its document and heading

#### Scenario: A built-in ID is read through the tool

- **WHEN** an agent calls `memory_read` with a built-in ID
- **THEN** the chunk is returned in the shared escaped data block

### Requirement: Memory HTTP reads expose documentation selectors

The authenticated list and search operations SHALL accept optional `origin` of `stored` or `built-in` and optional `audience` of `user`, `developer`, or `all`. Omitting both SHALL return stored entries. Supplying an audience without an origin SHALL imply `built-in`. Invalid values, or `origin=stored` combined with an audience, SHALL return `400 validation_error`. Results SHALL keep the existing envelope and pagination shape.

#### Scenario: Default HTTP reads use stored memory

- **WHEN** a client calls the list or search operation without either selector
- **THEN** only stored entries are returned

#### Scenario: HTTP reads select documentation

- **WHEN** a client supplies an audience or `origin=built-in`
- **THEN** only built-in documentation is returned
- **AND** each record includes origin, audiences, document, and heading

#### Scenario: Invalid selectors are rejected

- **WHEN** a client supplies an invalid origin or audience, or combines `origin=stored` with an audience
- **THEN** the API returns `400 validation_error` with the offending parameter

#### Scenario: Pagination follows the selected source

- **WHEN** a client pages through documentation results
- **THEN** the cursor continues over the same selected source and filters without duplicates or gaps

### Requirement: Documentation mutations are rejected

PATCH and DELETE on a built-in documentation ID SHALL return `409 memory_read_only` with a problem document. An unknown ID SHALL return `404 memory_not_found`. No mutation SHALL change the documentation artifact or stored memory.

#### Scenario: A built-in entry cannot be patched

- **WHEN** a client patches a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** the artifact and stored memory are unchanged

#### Scenario: A built-in entry cannot be deleted

- **WHEN** a client deletes a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** subsequent reads still return the chunk

#### Scenario: An unknown ID remains not found

- **WHEN** a client patches or deletes an ID that matches neither stored nor built-in memory
- **THEN** the API returns `404 memory_not_found`

### Requirement: Memory statistics distinguish documentation

The statistics operation SHALL continue to describe stored entries and SHALL additionally report whether built-in documentation is available and its chunk counts by audience. Documentation counts SHALL NOT change stored totals, deleted counts, scope counts, project counts, or the last stored write time.

#### Scenario: Documentation counts are reported

- **WHEN** statistics are read while documentation is available
- **THEN** the response identifies the available audiences and their chunk counts
- **AND** stored totals and scope counts remain unchanged

#### Scenario: Documentation is unavailable

- **WHEN** statistics are read without a loaded documentation artifact
- **THEN** the response reports documentation as unavailable
- **AND** stored statistics remain available

### Requirement: The memory guide covers built-in documentation

The built-in `using-memory` guide SHALL explain that built-in documentation is read-only, selected by audience, already present in memory, and must not be copied into stored entries. It SHALL describe when to use the documentation catalog and explicit search.

#### Scenario: The agent consults the guide with documentation available

- **WHEN** the agent loads `using-memory` on a server advertising `built-in-documentation`
- **THEN** the guide explains the documentation catalog, audience selection, and read-only status
- **AND** it directs the agent not to save documentation content as stored memory

#### Scenario: Documentation is unavailable

- **WHEN** the agent loads `using-memory` without built-in documentation
- **THEN** the guide retains its existing stored-memory guidance
- **AND** it does not claim that a documentation source is available
