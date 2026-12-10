# Spec Delta

## ADDED Requirements

### Requirement: The built-in documentation capability is advertised

Servers that load the packaged documentation artifact SHALL advertise `built-in-documentation` in `getInfo`. Servers without it SHALL omit the capability. The capability SHALL NOT introduce a new endpoint.

#### Scenario: A loaded artifact is advertised

- **WHEN** a client reads `getInfo` from a server with a valid documentation artifact
- **THEN** `built-in-documentation` appears in `capabilities`

#### Scenario: An absent artifact is omitted

- **WHEN** a client reads `getInfo` from a server without a loaded documentation artifact
- **THEN** `built-in-documentation` does not appear in `capabilities`

#### Scenario: No documentation endpoint is added

- **WHEN** a client discovers a server advertising `built-in-documentation`
- **THEN** documentation is available through the existing memory operations
- **AND** no new documentation endpoint is required

### Requirement: Memory entries expose origin and audiences

`MemoryEntry` SHALL include `origin` of `stored` or `built-in`, `audiences` containing `user` or `developer`, and nullable `document` and `heading`. Stored entries SHALL use empty audiences and null document and heading. Built-in entries SHALL use nonempty audiences and values for both document and heading.

#### Scenario: A stored entry is represented

- **WHEN** a client reads a stored memory entry
- **THEN** its origin is `stored`, its audiences are empty, and document and heading are null

#### Scenario: A built-in entry is represented

- **WHEN** a client reads a built-in documentation entry
- **THEN** its origin is `built-in`, its audiences are nonempty, and document and heading identify the source section

#### Scenario: Older clients ignore the fields

- **WHEN** a client validates an unchanged stored memory response that includes the new fields
- **THEN** the fields remain additive within v1

### Requirement: Memory read operations accept documentation selectors

Memory list and search SHALL accept optional `origin` of `stored` or `built-in` and optional `audience` of `user`, `developer`, or `all`. Omitting both SHALL select stored entries. Supplying an audience without an origin SHALL imply `built-in`. `origin=stored` with an audience, or any invalid value, SHALL return `400 validation_error`. Results SHALL keep the existing envelope and pagination shape.

#### Scenario: Default reads use stored memory

- **WHEN** a client omits both selectors
- **THEN** the response contains only stored entries

#### Scenario: Selectors choose documentation

- **WHEN** a client supplies an audience or `origin=built-in`
- **THEN** the response contains only built-in documentation matching the selection

#### Scenario: Invalid selectors are rejected

- **WHEN** a client supplies an invalid origin or audience, or combines `origin=stored` with an audience
- **THEN** the API returns `400 validation_error` with the offending parameter

#### Scenario: A cursor stays within the selected source

- **WHEN** a client follows a cursor produced for a documentation query
- **THEN** the next page continues the same source and filters
- **AND** no stored entry appears in the documentation page

### Requirement: Documentation mutations return the read-only problem

PATCH and DELETE on a built-in documentation ID SHALL return `409 memory_read_only` with a problem document. An unknown ID SHALL return `404 memory_not_found`. The response SHALL identify the requested ID and no mutation SHALL occur.

#### Scenario: A patch is rejected

- **WHEN** a client patches a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** the documentation artifact remains unchanged

#### Scenario: A delete is rejected

- **WHEN** a client deletes a built-in documentation ID
- **THEN** the API returns `409 memory_read_only`
- **AND** the entry remains readable

#### Scenario: An unknown ID remains not found

- **WHEN** a client patches or deletes an ID that is neither stored nor built-in
- **THEN** the API returns `404 memory_not_found`

### Requirement: Memory statistics expose documentation counts

The memory statistics response SHALL include optional `documentation` metadata reporting whether built-in documentation is available and its chunk counts by audience. Stored total, deleted, scope, and project counts and the last stored write time SHALL exclude documentation.

#### Scenario: Documentation counts are present

- **WHEN** a client reads statistics with documentation available
- **THEN** the response reports each available audience and its chunk count

#### Scenario: Documentation is unavailable

- **WHEN** a client reads statistics without a loaded artifact
- **THEN** the response reports documentation as unavailable

#### Scenario: Stored statistics are unchanged

- **WHEN** documentation is available
- **THEN** stored totals, deleted counts, scope counts, project counts, and last write time describe only stored memory
