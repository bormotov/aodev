# memory Specification

## Purpose

Defines how sessions label entries in shared memory and how those labels influence recall.

## Requirements

### Requirement: Memory entries carry the creating session's project

A stored memory entry SHALL carry an optional opaque project ID. On a session-originated write, the stored session's project ID SHALL supply the label. Entries without a project label SHALL be global.

#### Scenario: A project session creates an entry

- **WHEN** an internal memory writer creates an entry for a session associated with a project
- **THEN** the entry carries that session's project ID, including when the project has no usable directory

#### Scenario: A projectless write or legacy entry

- **WHEN** a projectless session creates an entry or recall encounters an existing entry without a project label
- **THEN** the entry is treated as global and its content is preserved

### Requirement: Project scope includes the session's project and global matches

A project-scoped query for a session with a project SHALL consider only matching entries labeled with that project ID and matching global entries. Recall SHALL retain the existing match order among eligible entries and apply the requested limit to that result.

#### Scenario: Eligible matches fill the requested limit

- **WHEN** a project-scoped query finds matches from its own project, global memory, and another project
- **THEN** only its own project and global matches are eligible for the result, even if another project's match ranked higher before filtering

### Requirement: All-memory scope prioritizes the session's project

An all-memory query SHALL consider matches across the shared store. For a session with a project, matches labeled with that project ID SHALL precede other matches. Within each group the existing match order SHALL apply. Recall SHALL apply the requested limit after ordering.

#### Scenario: Project matches outrank other matches

- **WHEN** an all-memory query for a project session finds a weaker match from its own project and stronger global and other-project matches
- **THEN** its own project's match comes first
- **AND** global and other-project matches keep their relative order and can fill any remaining slots

### Requirement: Projectless recall uses all memory without project priority

Queries for sessions without a project SHALL use all-memory scope and SHALL retain the existing match order across all matching entries before applying the requested limit.

#### Scenario: A projectless session recalls shared memory

- **WHEN** a projectless session queries memory and both labeled and global entries match
- **THEN** entries are eligible regardless of their label and follow the existing match order
