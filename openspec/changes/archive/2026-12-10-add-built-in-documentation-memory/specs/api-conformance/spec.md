# Spec Delta

## ADDED Requirements

### Requirement: Conformance covers built-in documentation

When `built-in-documentation` is advertised, the conformance suite SHALL verify the capability, default exclusion from stored reads, audience and origin selection, entry fields, direct read, read-only mutations, statistics counts, pagination, and invalid filter handling. When the capability is absent, documentation tests SHALL be skipped.

#### Scenario: A supporting server is exercised

- **WHEN** the suite runs against a server advertising `built-in-documentation`
- **THEN** it verifies that default list and search return only stored entries
- **AND** it selects documentation by audience and origin and validates origin, audiences, document, and heading
- **AND** it reads a documentation chunk by ID

#### Scenario: Documentation mutations are exercised

- **WHEN** the suite patches or deletes a built-in documentation ID
- **THEN** it receives `409 memory_read_only`
- **AND** the entry remains readable

#### Scenario: Documentation statistics are exercised

- **WHEN** the suite reads memory statistics
- **THEN** it validates the documentation availability and per-audience chunk counts
- **AND** stored totals remain separate

#### Scenario: Documentation pagination and validation are exercised

- **WHEN** the suite follows a documentation cursor or supplies invalid selectors
- **THEN** pages continue without stored entries or duplicates
- **AND** invalid selectors return `400 validation_error`

#### Scenario: An unsupported server is skipped

- **WHEN** the suite runs against a server that does not advertise `built-in-documentation`
- **THEN** documentation-specific tests are skipped
- **AND** the existing memory tests continue
